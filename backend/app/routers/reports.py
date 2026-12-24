"""レポートエンドポイント"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import require_account_scope
from app.database import get_db
from app.models import Account, PaymentMethod, Transaction, User
from app.schemas import (CategoryAverageItem, CategoryBreakdownItem,
                         DailySummaryItem, MonthlyOverviewResponse,
                         MonthlySummaryResponse, MonthlyTrendItem)
from app.utils.date_utils import parse_month_range, shift_month

router = APIRouter(prefix="/reports", tags=["reports"])


def build_category_breakdown(
    transactions: Sequence[Transaction],
    tx_type: str,
) -> list[CategoryBreakdownItem]:
    """指定種別のカテゴリ別集計を作成する"""
    grouped: dict[tuple[str | None, str], dict[str, int]] = {}
    total_amount = 0

    # カテゴリ別に件数と金額を集計する。
    for tx in transactions:
        if tx.type != tx_type:
            continue
        category_id = tx.category.id if tx.category else None
        category_name = tx.category.name if tx.category else "未分類"
        key = (category_id, category_name)
        if key not in grouped:
            grouped[key] = {"total_amount": 0, "transaction_count": 0}
        grouped[key]["total_amount"] += tx.amount
        grouped[key]["transaction_count"] += 1
        total_amount += tx.amount

    if not grouped:
        return []

    # 構築後に割合を計算し、金額順に並べる。
    denominator = abs(total_amount)
    items = [
        CategoryBreakdownItem(
            category_id=category_id,
            category_name=category_name,
            total_amount=values["total_amount"],
            transaction_count=values["transaction_count"],
            ratio=(abs(values["total_amount"]) / denominator) if denominator else 0,
        )
        for (category_id, category_name), values in grouped.items()
    ]
    return sorted(items, key=lambda item: abs(item.total_amount), reverse=True)


def build_daily_summaries(
    month_start: date,
    month_end: date,
    transactions: Sequence[Transaction],
) -> list[DailySummaryItem]:
    """指定月の日別収支を日付昇順で作成する"""
    daily_totals: dict[date, dict[str, int]] = defaultdict(lambda: {"income": 0, "expense": 0})

    # 日付ごとに収入と支出を集計する。
    for tx in transactions:
        daily_totals[tx.transaction_date][tx.type] += tx.amount

    items: list[DailySummaryItem] = []
    current = month_start
    while current <= month_end:
        income_total = daily_totals[current]["income"]
        expense_total = daily_totals[current]["expense"]
        items.append(
            DailySummaryItem(
                date=current,
                income_total=income_total,
                expense_total=expense_total,
                balance=income_total - expense_total,
            )
        )
        current += timedelta(days=1)

    return items


def build_category_averages(
    transactions: Sequence[Transaction],
    tx_type: str,
    average_months: int,
    month_keys: Sequence[str],
) -> list[CategoryAverageItem]:
    """指定種別のカテゴリ別月平均と中央値を作成する"""
    grouped: dict[tuple[str | None, str], dict[str, int]] = {}

    if average_months <= 0 or not month_keys:
        return []

    # 直前 n か月の月別金額をカテゴリごとに集計する。
    for tx in transactions:
        if tx.type != tx_type:
            continue
        category_id = tx.category.id if tx.category else None
        category_name = tx.category.name if tx.category else "未分類"
        key = (category_id, category_name)
        if key not in grouped:
            grouped[key] = {month_key: 0 for month_key in month_keys}
        tx_month = tx.transaction_date.strftime("%Y-%m")
        if tx_month in grouped[key]:
            grouped[key][tx_month] += tx.amount

    if not grouped:
        return []

    def calculate_median(values: list[int]) -> int:
        """整数リストの中央値を整数で返す"""
        sorted_values = sorted(values)
        center = len(sorted_values) // 2
        if len(sorted_values) % 2 == 1:
            return sorted_values[center]
        return round((sorted_values[center - 1] + sorted_values[center]) / 2)

    items = [
        CategoryAverageItem(
            category_id=category_id,
            category_name=category_name,
            average_amount=round(sum(monthly_amounts.values()) / average_months),
            median_amount=calculate_median(list(monthly_amounts.values())),
        )
        for (category_id, category_name), monthly_amounts in grouped.items()
    ]
    return sorted(
        items,
        key=lambda item: max(abs(item.average_amount), abs(item.median_amount)),
        reverse=True,
    )


def build_monthly_trend(
    base_month_start: date,
    transactions: Sequence[Transaction],
    months: int = 6,
) -> list[MonthlyTrendItem]:
    """基準月を含む直近数か月の推移を作成する"""
    month_totals: dict[str, dict[str, int]] = defaultdict(lambda: {"income": 0, "expense": 0})

    # 取得済み取引を月単位で再集計する。
    for tx in transactions:
        month_key = tx.transaction_date.strftime("%Y-%m")
        month_totals[month_key][tx.type] += tx.amount

    trend: list[MonthlyTrendItem] = []
    start_month = shift_month(base_month_start, -(months - 1))
    for offset in range(months):
        current_month = shift_month(start_month, offset)
        month_key = current_month.strftime("%Y-%m")
        income_total = month_totals[month_key]["income"]
        expense_total = month_totals[month_key]["expense"]
        trend.append(
            MonthlyTrendItem(
                month=month_key,
                income_total=income_total,
                expense_total=expense_total,
                balance=income_total - expense_total,
            )
        )

    return trend


@router.get("/monthly-summary", response_model=MonthlySummaryResponse)
async def get_monthly_summary(
    account_id: str,
    month: str = Query(..., description="YYYY-MM 形式"),
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
) -> MonthlySummaryResponse:
    """指定月の月次収支サマリーを返す"""
    _, account = ctx
    month_start, month_end = parse_month_range(month)

    # 指定月の取引を取得し、基本サマリーを計算する（プリペイド支払いは除外）。
    stmt = (
        select(Transaction)
        .outerjoin(PaymentMethod, Transaction.payment_method_id == PaymentMethod.id)
        .where(
            and_(
                Transaction.account_id == account.id,
                Transaction.transaction_date >= month_start,
                Transaction.transaction_date <= month_end,
                Transaction.deleted_at.is_(None),
                Transaction.cancelled_at.is_(None),
                or_(
                    Transaction.payment_method_id.is_(None),
                    PaymentMethod.type != "prepaid",
                ),
            )
        )
    )
    result = await db.execute(stmt)
    transactions = result.scalars().all()

    # 収入と支出を集計
    income_total = 0
    expense_total = 0
    for tx in transactions:
        if tx.type == "income":
            income_total += tx.amount
        elif tx.type == "expense":
            expense_total += tx.amount

    balance = income_total - expense_total

    return MonthlySummaryResponse(
        month=month, income_total=income_total, expense_total=expense_total, balance=balance
    )


@router.get("/monthly-overview", response_model=MonthlyOverviewResponse)
async def get_monthly_overview(
    account_id: str,
    month: str = Query(..., description="YYYY-MM 形式"),
    average_months: int = Query(3, ge=1, le=12, description="支出カテゴリ平均の対象月数"),
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
) -> MonthlyOverviewResponse:
    """指定月の詳細集計レポートを返す"""
    _, account = ctx
    month_start, month_end = parse_month_range(month)
    trend_start = shift_month(month_start, -5)
    average_start = shift_month(month_start, -average_months)
    average_end = month_start - timedelta(days=1)
    average_month_keys = [
        shift_month(average_start, offset).strftime("%Y-%m") for offset in range(average_months)
    ]

    # 当月の詳細表示用にカテゴリ付き取引を取得する（プリペイド支払いは除外）。
    month_stmt = (
        select(Transaction)
        .outerjoin(PaymentMethod, Transaction.payment_method_id == PaymentMethod.id)
        .options(selectinload(Transaction.category))
        .where(
            and_(
                Transaction.account_id == account.id,
                Transaction.transaction_date >= month_start,
                Transaction.transaction_date <= month_end,
                Transaction.deleted_at.is_(None),
                Transaction.cancelled_at.is_(None),
                or_(
                    Transaction.payment_method_id.is_(None),
                    PaymentMethod.type != "prepaid",
                ),
            )
        )
    )
    month_result = await db.execute(month_stmt)
    month_transactions = month_result.scalars().all()

    # 推移表示用に直近6か月の取引をまとめて取得する（プリペイド支払いは除外）。
    trend_stmt = (
        select(Transaction)
        .outerjoin(PaymentMethod, Transaction.payment_method_id == PaymentMethod.id)
        .where(
            and_(
                Transaction.account_id == account.id,
                Transaction.transaction_date >= trend_start,
                Transaction.transaction_date <= month_end,
                Transaction.deleted_at.is_(None),
                Transaction.cancelled_at.is_(None),
                or_(
                    Transaction.payment_method_id.is_(None),
                    PaymentMethod.type != "prepaid",
                ),
            )
        )
    )
    trend_result = await db.execute(trend_stmt)
    trend_transactions = trend_result.scalars().all()

    # 支出カテゴリ平均用に、対象月を除いた直前 n か月の取引を取得する（プリペイド支払いは除外）。
    average_stmt = (
        select(Transaction)
        .outerjoin(PaymentMethod, Transaction.payment_method_id == PaymentMethod.id)
        .options(selectinload(Transaction.category))
        .where(
            and_(
                Transaction.account_id == account.id,
                Transaction.transaction_date >= average_start,
                Transaction.transaction_date <= average_end,
                Transaction.deleted_at.is_(None),
                Transaction.cancelled_at.is_(None),
                or_(
                    Transaction.payment_method_id.is_(None),
                    PaymentMethod.type != "prepaid",
                ),
            )
        )
    )
    average_result = await db.execute(average_stmt)
    average_transactions = average_result.scalars().all()

    income_transactions = [tx for tx in month_transactions if tx.type == "income"]
    expense_transactions = [tx for tx in month_transactions if tx.type == "expense"]
    income_total = sum(tx.amount for tx in income_transactions)
    expense_total = sum(tx.amount for tx in expense_transactions)

    return MonthlyOverviewResponse(
        month=month,
        income_total=income_total,
        expense_total=expense_total,
        balance=income_total - expense_total,
        transaction_count=len(month_transactions),
        income_transaction_count=len(income_transactions),
        expense_transaction_count=len(expense_transactions),
        income_by_category=build_category_breakdown(month_transactions, "income"),
        expense_by_category=build_category_breakdown(month_transactions, "expense"),
        expense_average_months=average_months,
        expense_average_start_month=average_start.strftime("%Y-%m"),
        expense_average_end_month=average_end.strftime("%Y-%m"),
        expense_average_by_category=build_category_averages(
            average_transactions,
            "expense",
            average_months,
            average_month_keys,
        ),
        daily_summaries=build_daily_summaries(month_start, month_end, month_transactions),
        monthly_trend=build_monthly_trend(month_start, trend_transactions),
    )
