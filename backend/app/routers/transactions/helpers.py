"""取引ルーター用の共有ヘルパー"""

import logging
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import PaymentMethod, SettlementPeriod, Transaction
from app.services.settlement_calculator import (
    calculate_date_for_settlement_month, calculate_settlement_month)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ひらがな ⇔ カタカナ変換ヘルパー
# ---------------------------------------------------------------------------

def to_hiragana(text: str) -> str:
    """カタカナをひらがなに変換する（その他の文字はそのまま）"""
    return "".join(
        chr(ord(c) - 0x60) if "\u30A1" <= c <= "\u30F6" else c for c in text
    )


def to_katakana(text: str) -> str:
    """ひらがなをカタカナに変換する（その他の文字はそのまま）"""
    return "".join(
        chr(ord(c) + 0x60) if "\u3041" <= c <= "\u3096" else c for c in text
    )


# ---------------------------------------------------------------------------
# DB ヘルパー
# ---------------------------------------------------------------------------

async def load_transaction_with_relations(
    db: AsyncSession, transaction_id: str
) -> Transaction:
    """リレーションを含む取引を取得する"""
    result = await db.execute(
        select(Transaction)
        .options(
            selectinload(Transaction.category),
            selectinload(Transaction.payment_method),
            selectinload(Transaction.settlement_period),
            selectinload(Transaction.receipt_image),
        )
        .where(Transaction.id == transaction_id)
    )
    t = result.scalar_one_or_none()
    if t is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="取引が見つかりません",
        )
    return t


async def get_or_create_settlement_period(
    db: AsyncSession,
    account_id: str,
    payment_method: PaymentMethod,
    transaction_date: date,
    override_year_month: str | None = None,
) -> SettlementPeriod | None:
    """
    取引の利用日と支払い方法から、対応する SettlementPeriod を取得または新規作成して返す。
    カード払い以外の場合は None を返す。
    override_year_month が指定された場合は自動算出した年月の代わりにそれを使用する。
    """
    year_month = override_year_month or calculate_settlement_month(transaction_date, payment_method)
    if year_month is None:
        return None

    result = await db.execute(
        select(SettlementPeriod).where(
            and_(
                SettlementPeriod.account_id == account_id,
                SettlementPeriod.payment_method_id == payment_method.id,
                SettlementPeriod.year_month == year_month,
            )
        )
    )
    sp = result.scalar_one_or_none()
    if sp is not None:
        return sp

    settlement_date = calculate_date_for_settlement_month(year_month, payment_method)

    sp = SettlementPeriod(
        account_id=account_id,
        payment_method_id=payment_method.id,
        year_month=year_month,
        settlement_date=settlement_date,
    )
    db.add(sp)
    await db.flush()
    return sp


async def ensure_settlement_periods_not_reconciled(
    db: AsyncSession,
    settlement_period_ids: list[str | None],
    allow_reconciled: bool,
) -> None:
    """指定した SettlementPeriod に照合済みのものがあれば 409 を送出する。
    allow_reconciled が True の場合（利用者が確認済みの場合）はチェックしない。
    """
    if allow_reconciled:
        return
    ids = {sp_id for sp_id in settlement_period_ids if sp_id is not None}
    if not ids:
        return

    result = await db.execute(
        select(SettlementPeriod)
        .options(selectinload(SettlementPeriod.payment_method))
        .where(
            and_(
                SettlementPeriod.id.in_(ids),
                SettlementPeriod.reconciled.is_(True),
            )
        )
        .order_by(SettlementPeriod.year_month)
    )
    reconciled = result.scalars().all()
    if not reconciled:
        return

    labels = "、".join(
        f"{sp.payment_method.name} {int(sp.year_month[:4])}年{int(sp.year_month[5:])}月引落"
        for sp in reconciled
    )
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            f"照合済みの引き落とし月（{labels}）の集計が変わるため実行しませんでした。"
            "照合済みの集計を変更してよい場合は allow_reconciled に true を指定してください。"
        ),
    )


async def delete_settlement_period_if_orphaned(
    db: AsyncSession, settlement_period_id: str | None
) -> None:
    """取引が 1 件も紐づかなくなった SettlementPeriod を削除する。
    論理削除された取引が残っている場合は、復元したときに元のサイクルへ戻せるよう削除しない。
    """
    if settlement_period_id is None:
        return

    sp = await db.get(SettlementPeriod, settlement_period_id)
    if sp is None:
        return

    remaining = await db.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.settlement_period_id == settlement_period_id)
    )
    if remaining:
        return

    await db.delete(sp)
    await db.flush()


# ---------------------------------------------------------------------------
# Embedding バックグラウンド生成
# ---------------------------------------------------------------------------

async def generate_and_store_embedding_bg(
    transaction_id: str,
    account_id: str,
    description: str,
) -> None:
    """取引の description の Embedding を生成してDBに保存するバックグラウンドタスク"""
    from sqlalchemy import select as sa_select

    from app.database import AsyncSessionLocal
    from app.models import AppSettings
    from app.services.embedding_store import (generate_embedding,
                                              store_embedding)
    from app.services.openai_client import resolve_llm_config

    try:
        async with AsyncSessionLocal() as session:
            config = await resolve_llm_config(session)
            if config is None:
                return

            embedding_model_row = await session.execute(
                sa_select(AppSettings).where(AppSettings.key == "embedding_model")
            )
            em_setting = embedding_model_row.scalar_one_or_none()
            embedding_model = em_setting.value if em_setting and em_setting.value else "text-embedding-3-small"

            embedding = await generate_embedding(
                text_input=description,
                config=config,
                model=embedding_model,
            )
            await store_embedding(session, transaction_id, account_id, embedding)
            await session.commit()
    except Exception:
        logger.warning("Embedding 生成に失敗: transaction_id=%s", transaction_id, exc_info=True)
