"""カード決済サイクルエンドポイント"""

import calendar
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import require_account_scope
from app.database import get_db
from app.models import User  # Transaction は selectinload で必要
from app.models import Account, PaymentMethod, SettlementPeriod, Transaction
from app.schemas import (CategorySummary, SettlementCalculationResponse,
                         SettlementGroup, SettlementGroupItem)
from app.services.settlement_calculator import (
    calculate_date_for_settlement_month, calculate_settlement_month)
from app.utils.date_utils import parse_month

router = APIRouter(prefix="/settlements", tags=["settlements"])


@router.get("")
async def list_settlements(
    account_id: str,
    card_id: str | None = Query(None, description="支払い方法 ID でフィルタ"),
    month: str | None = Query(None, description="YYYY-MM 形式でフィルタ"),
    reconciled: bool | None = Query(
        None, description="True=照合済みのみ / False=未照合のみ / 未指定=全件"
    ),
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
) -> list[SettlementGroup]:
    """
    カード決済サイクル一覧を取得する。
    SettlementPeriod ベースでグループ化して返す。
    """
    _, account = ctx
    # credit_card の支払い方法を取得（口座スコープ）
    pm_query = select(PaymentMethod).where(
        and_(PaymentMethod.type == "credit_card", PaymentMethod.account_id == account.id)
    )
    if card_id:
        pm_query = pm_query.where(PaymentMethod.id == card_id)
    pm_result = await db.execute(pm_query)
    payment_methods = {pm.id: pm for pm in pm_result.scalars().all()}

    if not payment_methods:
        return []

    # SettlementPeriod ベースの取得
    sp_conditions = [
        SettlementPeriod.account_id == account.id,
        SettlementPeriod.payment_method_id.in_(payment_methods.keys()),
    ]
    if month:
        year, month_num = parse_month(month)
        # year_month フィルタ or settlement_date の月フィルタ
        month_start = date(year, month_num, 1)
        last_day = calendar.monthrange(year, month_num)[1]
        month_end = date(year, month_num, last_day)
        sp_conditions.append(
            SettlementPeriod.settlement_date.between(month_start, month_end)
        )
    if reconciled is not None:
        sp_conditions.append(SettlementPeriod.reconciled == reconciled)

    sp_result = await db.execute(
        select(SettlementPeriod).where(and_(*sp_conditions))
    )
    settlement_periods = sp_result.scalars().all()

    settlement_groups: list[SettlementGroup] = []
    sp_ids = [sp.id for sp in settlement_periods]

    # SP に紐づく取引を一括取得
    if sp_ids:
        txn_result = await db.execute(
            select(Transaction)
            .options(selectinload(Transaction.category))
            .where(
                and_(
                    Transaction.account_id == account.id,
                    Transaction.settlement_period_id.in_(sp_ids),
                    Transaction.deleted_at.is_(None),
                )
            )
            .order_by(Transaction.transaction_date)
        )
        all_txns = txn_result.scalars().all()
        txn_by_sp: dict[str, list[Transaction]] = {}
        for t in all_txns:
            txn_by_sp.setdefault(t.settlement_period_id, []).append(t)  # type: ignore[arg-type]

        for sp in sorted(settlement_periods, key=lambda s: (s.settlement_date or date.min, s.payment_method_id)):
            if sp.settlement_date is None:
                continue
            pm = payment_methods.get(sp.payment_method_id)
            pm_name = pm.name if pm else "不明"
            group_txns = txn_by_sp.get(sp.id, [])
            if not group_txns:
                # 取引が 1 件も残っていないサイクルは照合するものが無いので返さない（取引一覧の口座変動ビューと揃える）
                continue
            # キャンセル済み取引は集計から除外する（取引一覧の口座変動ビューと揃える）
            total = sum(t.amount for t in group_txns if t.cancelled_at is None)

            items = [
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

            settlement_groups.append(
                SettlementGroup(
                    payment_method_id=sp.payment_method_id,
                    payment_method_name=pm_name,
                    settlement_date=sp.settlement_date,
                    settlement_period_id=sp.id,
                    year_month=sp.year_month,
                    total_amount=total,
                    reconciled=sp.reconciled,
                    transactions=items,
                )
            )

    return settlement_groups


@router.get("/calculate")
async def calculate_settlement(
    account_id: str,
    transaction_date: date = Query(..., description="取引日（YYYY-MM-DD）"),
    payment_method_id: str = Query(..., description="支払い方法 ID"),
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
) -> SettlementCalculationResponse:
    """取引日と支払い方法から引き落とし月・引き落とし日を算出する"""
    from fastapi import HTTPException, status

    _, account = ctx
    result = await db.execute(
        select(PaymentMethod).where(
            and_(
                PaymentMethod.id == payment_method_id,
                PaymentMethod.account_id == account.id,
            )
        )
    )
    pm = result.scalar_one_or_none()
    if pm is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="支払い方法が見つかりません",
        )

    settlement_month = calculate_settlement_month(transaction_date, pm)
    settlement_date_val = (
        calculate_date_for_settlement_month(settlement_month, pm)
        if settlement_month
        else None
    )

    return SettlementCalculationResponse(
        settlement_month=settlement_month,
        settlement_date=settlement_date_val,
    )
