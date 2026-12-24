"""取引一覧・取得系エンドポイント"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import require_account_jwt_only, require_account_scope
from app.database import get_db
from app.models import (Account, PaymentMethod, SettlementPeriod, Transaction,
                        User)
from app.schemas import (CategorySummary, SettlementGroupItem,
                         SettlementViewItem, SuggestRequest, SuggestResponse,
                         SuggestResultItem, TransactionResponse)
from app.services.auto_categorize import suggest_category
from app.services.settlement_calculator import \
    calculate_usage_period_for_settlement_month
from app.utils.date_utils import month_range, parse_month


def register_listing_routes(router: APIRouter) -> None:
    """一覧・取得系ルートを router に登録する"""

    @router.get("")
    async def list_transactions(
        account_id: str,
        month: str = Query(..., description="YYYY-MM 形式"),
        view: str = Query(
            "transaction_date",
            description="transaction_date（利用日ベース）または settlement（口座変動ベース）",
        ),
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
    ) -> list[TransactionResponse] | list[SettlementViewItem]:
        """月別取引一覧を取得する"""
        _, account = ctx
        year, month_num = parse_month(month)
        month_start, month_end = month_range(year, month_num)

        if view == "transaction_date":
            return await _list_by_transaction_date(db, account.id, month_start, month_end)
        elif view == "settlement":
            return await _list_by_settlement(db, account.id, month_start, month_end)
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="view は 'transaction_date' または 'settlement' を指定してください",
            )

    @router.get("/frequently-used")
    async def get_frequently_used(
        account_id: str,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
    ) -> dict[str, list[str]]:
        """現在のユーザー・口座で最近よく使われた支払い方法・カテゴリの上位3件を返す

        GUI入力時の初期値候補を返すだけの補助機能であり、外部連携での用途がないため
        require_account_jwt_only でAPIキー認証を拒否し、ログインユーザーのみに限定する。
        """
        current_user, account = ctx

        pm_result = await db.execute(
            select(Transaction.payment_method_id)
            .where(
                and_(
                    Transaction.account_id == account.id,
                    Transaction.user_id == current_user.id,
                    Transaction.payment_method_id.is_not(None),
                    Transaction.deleted_at.is_(None),
                )
            )
            .group_by(Transaction.payment_method_id)
            .order_by(func.max(Transaction.updated_at).desc())
            .limit(3)
        )
        payment_method_ids = [
            pm_id for pm_id in pm_result.scalars().all() if pm_id is not None
        ]

        cat_result = await db.execute(
            select(Transaction.category_id)
            .where(
                and_(
                    Transaction.account_id == account.id,
                    Transaction.user_id == current_user.id,
                    Transaction.category_id.is_not(None),
                    Transaction.deleted_at.is_(None),
                )
            )
            .group_by(Transaction.category_id)
            .order_by(func.max(Transaction.updated_at).desc())
            .limit(3)
        )
        category_ids = [
            cat_id for cat_id in cat_result.scalars().all() if cat_id is not None
        ]

        return {
            "payment_method_ids": payment_method_ids,
            "category_ids": category_ids,
        }

    @router.post("/suggest")
    async def suggest_transaction_category(
        account_id: str,
        request: SuggestRequest,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
    ) -> SuggestResponse:
        """description に基づいてカテゴリ・支払方法を推測する（提案チップ用）

        GUI入力時の提案チップ表示専用であり、外部連携での用途がないため
        require_account_jwt_only でAPIキー認証を拒否し、ログインユーザーのみに限定する。
        """
        _, account = ctx
        results = await suggest_category(
            db=db,
            account_id=account.id,
            description=request.description,
            tx_type=request.type,
            mode=request.mode,
        )
        return SuggestResponse(
            results=[
                SuggestResultItem(
                    category_id=r.category_id,
                    category_name=r.category_name,
                    payment_method_id=r.payment_method_id,
                    payment_method_name=r.payment_method_name,
                    confidence=r.confidence,
                    source=r.source,
                )
                for r in results
            ]
        )

    @router.get("/recent")
    async def list_recent_transactions(
        account_id: str,
        limit: int = Query(20, ge=1, le=100, description="取得件数"),
        offset: int = Query(0, ge=0, description="取得開始位置"),
        include_deleted: bool = Query(False, description="論理削除済みの取引も含めるか"),
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
    ) -> list[TransactionResponse]:
        """最近作成・更新された取引を返す。include_deleted=true の場合、論理削除済みも含む"""
        _, account = ctx
        conditions = [Transaction.account_id == account.id]
        if not include_deleted:
            conditions.append(Transaction.deleted_at.is_(None))
        result = await db.execute(
            select(Transaction)
            .options(
                selectinload(Transaction.category),
                selectinload(Transaction.payment_method),
                selectinload(Transaction.settlement_period),
                selectinload(Transaction.receipt_image),
            )
            .where(and_(*conditions))
            .order_by(Transaction.updated_at.desc(), Transaction.id.desc())
            .offset(offset)
            .limit(limit)
        )
        transactions = result.scalars().all()
        return [TransactionResponse.model_validate(t) for t in transactions]

    @router.get("/pending")
    async def list_pending_transactions(
        account_id: str,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
    ) -> list[TransactionResponse]:
        """未確認（pending）の取引をすべて返す（古い順）"""
        _, account = ctx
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
                    Transaction.account_id == account.id,
                    Transaction.status == "pending",
                    Transaction.deleted_at.is_(None),
                    Transaction.cancelled_at.is_(None),
                )
            )
            .order_by(Transaction.transaction_date.asc(), Transaction.created_at.asc())
        )
        transactions = result.scalars().all()
        return [TransactionResponse.model_validate(t) for t in transactions]


async def _list_by_transaction_date(
    db: AsyncSession,
    account_id: str,
    month_start: date,
    month_end: date,
) -> list[TransactionResponse]:
    """利用日ベースの取引一覧"""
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
                Transaction.account_id == account_id,
                Transaction.transaction_date >= month_start,
                Transaction.transaction_date <= month_end,
                Transaction.deleted_at.is_(None),
            )
        )
        .order_by(Transaction.transaction_date.desc(), Transaction.sort_order.asc(), Transaction.created_at.desc())
    )
    transactions = result.scalars().all()
    return [TransactionResponse.model_validate(t) for t in transactions]


async def _list_by_settlement(
    db: AsyncSession,
    account_id: str,
    month_start: date,
    month_end: date,
) -> list[SettlementViewItem]:
    """口座変動ベースの取引一覧を構築する。"""
    year_month = f"{month_start.year}-{month_start.month:02d}"

    cc_result = await db.execute(
        select(PaymentMethod).where(
            and_(
                PaymentMethod.account_id == account_id,
                PaymentMethod.type == "credit_card",
            )
        )
    )
    credit_card_ids = {pm.id: pm for pm in cc_result.scalars().all()}

    sp_result = await db.execute(
        select(SettlementPeriod).where(
            and_(
                SettlementPeriod.account_id == account_id,
                SettlementPeriod.year_month == year_month,
                SettlementPeriod.payment_method_id.in_(credit_card_ids.keys()) if credit_card_ids else (SettlementPeriod.id == "__never__"),
            )
        )
    )
    settlement_periods = {sp.id: sp for sp in sp_result.scalars().all()}

    cc_transactions: list[Transaction] = []
    if settlement_periods:
        cc_txn_result = await db.execute(
            select(Transaction)
            .options(
                selectinload(Transaction.category),
                selectinload(Transaction.payment_method),
            )
            .where(
                and_(
                    Transaction.account_id == account_id,
                    Transaction.settlement_period_id.in_(settlement_periods.keys()),
                    Transaction.deleted_at.is_(None),
                )
            )
            .order_by(
                Transaction.transaction_date,
                Transaction.sort_order,
                Transaction.created_at.desc(),
            )
        )
        cc_transactions = list(cc_txn_result.scalars().all())

    all_cc_txn_ids = {t.id for t in cc_transactions}
    other_conditions = [
        Transaction.account_id == account_id,
        Transaction.transaction_date >= month_start,
        Transaction.transaction_date <= month_end,
        Transaction.deleted_at.is_(None),
    ]
    if all_cc_txn_ids:
        other_conditions.append(Transaction.id.not_in(all_cc_txn_ids))
    if credit_card_ids:
        other_conditions.append(
            or_(
                Transaction.payment_method_id.is_(None),
                ~Transaction.payment_method_id.in_(credit_card_ids.keys()),
            )
        )

    other_transactions_result = await db.execute(
        select(Transaction)
        .options(
            selectinload(Transaction.category),
            selectinload(Transaction.payment_method),
        )
        .where(and_(*other_conditions))
        .order_by(Transaction.transaction_date, Transaction.created_at.desc())
    )
    other_transactions = other_transactions_result.scalars().all()

    items: list[SettlementViewItem] = []

    sp_txn_map: dict[str, list[Transaction]] = {}
    for t in cc_transactions:
        if t.settlement_period_id:
            sp_txn_map.setdefault(t.settlement_period_id, []).append(t)

    for sp_id, group_txns in sp_txn_map.items():
        sp = settlement_periods[sp_id]
        pm = credit_card_ids.get(sp.payment_method_id)
        pm_name = pm.name if pm else "不明なカード"
        # キャンセル済み取引は集計から除外する
        total = sum(t.amount for t in group_txns if t.cancelled_at is None)

        usage_period = calculate_usage_period_for_settlement_month(sp.year_month, pm) if pm else None
        if usage_period:
            period_start, period_end = usage_period
        else:
            dates = sorted(t.transaction_date for t in group_txns)
            period_start, period_end = dates[0], dates[-1]
        period_label = f"{period_start.month}/{period_start.day}〜{period_end.month}/{period_end.day}"

        display_date = sp.settlement_date or month_start

        group_items = [
            SettlementGroupItem(
                id=t.id,
                transaction_date=t.transaction_date,
                description=t.description,
                amount=t.amount,
                category=(
                    CategorySummary(id=t.category.id, name=t.category.name)
                    if t.category
                    else None
                ),
                status=t.status,
                cancelled_at=t.cancelled_at,
            )
            for t in group_txns
        ]

        items.append(
            SettlementViewItem(
                display_date=display_date,
                type="expense",
                label=pm_name,
                amount=total,
                is_recurring=False,
                sort_order=sp.sort_order,
                is_card_group=True,
                payment_method_id=sp.payment_method_id,
                payment_method_name=pm_name,
                period_label=period_label,
                items=group_items,
                settlement_period_id=sp.id,
                reconciled=sp.reconciled,
            )
        )

    for t in other_transactions:
        items.append(
            SettlementViewItem(
                display_date=t.transaction_date,
                type=t.type,  # type: ignore[arg-type]
                label=t.description or (
                    t.payment_method.name if t.payment_method else "不明"
                ),
                amount=t.amount,
                is_recurring=t.is_recurring,
                sort_order=t.sort_order,
                is_card_group=False,
                payment_method_id=t.payment_method_id,
                payment_method_name=(
                    t.payment_method.name if t.payment_method else None
                ),
                payment_method_type=(
                    t.payment_method.type if t.payment_method else None
                ),
                transaction_id=t.id,
                status=t.status,
                cancelled_at=t.cancelled_at,
            )
        )

    items.sort(key=lambda x: (-x.display_date.toordinal(), x.sort_order))

    return items
