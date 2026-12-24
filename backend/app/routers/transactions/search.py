"""取引検索エンドポイント"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import require_account_jwt_only, require_account_scope
from app.database import get_db
from app.models import Account, AppSettings, Transaction, User
from app.schemas import TransactionResponse

from .helpers import to_hiragana, to_katakana

sub_router = APIRouter(tags=["transactions"])


@sub_router.get("/description-completions")
async def description_completions(
    account_id: str,
    q: str = Query("", min_length=1, description="部分一致キーワード"),
    limit: int = Query(10, ge=1, le=30, description="最大件数"),
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> list[str]:
    """内容の部分一致でユニークな description を最新順に返す（ひらがな/カタカナ互換）

    GUIの入力オートコンプリート専用であり、外部連携での用途がないため
    require_account_jwt_only でAPIキー認証を拒否し、ログインユーザーのみに限定する。
    """
    _, account = ctx
    q_stripped = q.strip()
    if not q_stripped:
        return []

    q_hira = to_hiragana(q_stripped)
    q_kata = to_katakana(q_stripped)
    like_conditions = [Transaction.description.ilike(f"%{q_stripped}%")]
    if q_hira != q_stripped:
        like_conditions.append(Transaction.description.ilike(f"%{q_hira}%"))
    if q_kata != q_stripped:
        like_conditions.append(Transaction.description.ilike(f"%{q_kata}%"))

    result = await db.execute(
        select(Transaction.description, func.max(Transaction.transaction_date).label("latest"))
        .where(
            and_(
                Transaction.account_id == account.id,
                or_(*like_conditions),
                Transaction.description.is_not(None),
                Transaction.description != "",
                Transaction.deleted_at.is_(None),
            )
        )
        .group_by(Transaction.description)
        .order_by(func.max(Transaction.transaction_date).desc())
        .limit(limit)
    )
    return [row[0] for row in result.fetchall()]


@sub_router.get("/search")
async def search_transactions(
    account_id: str,
    q: str = Query("", description="検索キーワード（説明文の部分一致）"),
    amount_min: int | None = Query(None, ge=0, description="最小金額"),
    amount_max: int | None = Query(None, ge=0, description="最大金額"),
    type: str | None = Query(None, description="income or expense"),
    category_id: str | None = Query(None, description="カテゴリ ID"),
    payment_method_id: str | None = Query(None, description="支払い方法 ID"),
    status: str | None = Query(None, description="pending or confirmed"),
    limit: int = Query(50, ge=1, le=200, description="取得件数"),
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
) -> list[TransactionResponse]:
    """取引を検索する（全期間横断）"""
    _, account = ctx
    stmt = select(Transaction).options(
        selectinload(Transaction.category),
        selectinload(Transaction.payment_method),
        selectinload(Transaction.settlement_period),
        selectinload(Transaction.receipt_image),
    )

    conditions: list = [Transaction.account_id == account.id, Transaction.deleted_at.is_(None)]
    if q:
        q_hira = to_hiragana(q)
        q_kata = to_katakana(q)
        kana_conds = [Transaction.description.ilike(f"%{v}%") for v in {q, q_hira, q_kata}]
        conditions.append(or_(*kana_conds))
    if amount_min is not None:
        conditions.append(Transaction.amount >= amount_min)
    if amount_max is not None:
        conditions.append(Transaction.amount <= amount_max)
    if type and type in ("income", "expense"):
        conditions.append(Transaction.type == type)
    if category_id:
        conditions.append(Transaction.category_id == category_id)
    if payment_method_id:
        conditions.append(Transaction.payment_method_id == payment_method_id)
    if status and status in ("pending", "confirmed"):
        conditions.append(Transaction.status == status)

    stmt = stmt.where(and_(*conditions))
    stmt = stmt.order_by(Transaction.transaction_date.desc()).limit(limit)

    result = await db.execute(stmt)
    transactions = result.scalars().all()
    return [TransactionResponse.model_validate(t) for t in transactions]


@sub_router.get("/search/semantic")
async def search_transactions_semantic(
    account_id: str,
    q: str = Query(..., min_length=1, description="検索クエリ（意味検索）"),
    limit: int = Query(50, ge=1, le=200, description="取得件数"),
    threshold: float | None = Query(None, ge=0.0, le=1.0, description="類似度しきい値（省略時は AppSettings 設定値を使用）"),
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
) -> list[TransactionResponse]:
    """Embedding ベクトル類似度で取引を意味検索する（全期間横断）"""
    from app.services.embedding_store import generate_embedding, search_similar
    from app.services.openai_client import resolve_llm_config

    _, account = ctx

    config = await resolve_llm_config(db)
    if config is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="LLM の認証情報が設定されていません")

    rows = await db.execute(
        select(AppSettings).where(
            AppSettings.key.in_(["embedding_model", "embedding_similarity_threshold"])
        )
    )
    settings: dict[str, str] = {r.key: r.value for r in rows.scalars().all() if r.value}

    embedding_model = settings.get("embedding_model", "text-embedding-3-small")
    similarity_threshold = threshold if threshold is not None else float(settings.get("embedding_similarity_threshold", "0.80"))

    try:
        query_embedding = await generate_embedding(
            text_input=q.strip(),
            config=config,
            model=embedding_model,
        )
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Embedding 生成に失敗しました: {e}") from e

    similar = await search_similar(
        db, account.id, query_embedding,
        limit=limit,
        similarity_threshold=similarity_threshold,
    )
    if not similar:
        return []

    tx_ids = [s.transaction_id for s in similar]
    result = await db.execute(
        select(Transaction)
        .options(
            selectinload(Transaction.category),
            selectinload(Transaction.payment_method),
            selectinload(Transaction.settlement_period),
            selectinload(Transaction.receipt_image),
        )
        .where(
            and_(
                Transaction.id.in_(tx_ids),
                Transaction.account_id == account.id,
                Transaction.deleted_at.is_(None),
            )
        )
    )
    tx_map = {t.id: t for t in result.scalars().all()}
    distance_map = {s.transaction_id: s.distance for s in similar}
    ordered = sorted(
        [tx_map[sid] for sid in distance_map if sid in tx_map],
        key=lambda t: (distance_map[t.id], -t.transaction_date.toordinal()),
    )
    return [TransactionResponse.model_validate(t) for t in ordered]
