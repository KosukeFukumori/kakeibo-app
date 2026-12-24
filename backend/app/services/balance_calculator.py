"""残高計算サービス"""

import calendar
from datetime import date, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, PaymentMethod, SettlementPeriod, Transaction
from app.schemas import AnnualUsageItem
from app.utils.date_utils import today_jst


async def calculate_balance(db: AsyncSession, account: Account) -> dict[str, int]:
    """
    口座残高・今後の支払い予定額・今後の収入予定額・実残高を算出する。

    現在の口座残高（口座変動ベース）= account.initial_balance
      + transaction_date が今日以前の income の amount 合計
      - 口座から引き落とし済みの expense 合計（SettlementPeriod.settlement_date が今日以前、または settlement_period_id が NULL＝即時引き落とし で transaction_date が今日以前）

    今後の支払い予定額 = SettlementPeriod.settlement_date が明日以降の支出（カード引き落とし）
      + settlement_period_id が NULL で transaction_date が明日以降の支出（現金支払い予定）

    今後の収入予定額 = transaction_date が明日以降の income の amount 合計

    実残高 = 現在の口座残高 - 今後の支払い予定額 + 今後の収入予定額
    """
    initial_balance = account.initial_balance
    today = today_jst()

    # 収入合計（今日以前に計上されたもののみ）
    income_row = await db.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            and_(
                Transaction.account_id == account.id,
                Transaction.type == "income",
                Transaction.transaction_date <= today,
                Transaction.deleted_at.is_(None),
                Transaction.cancelled_at.is_(None),
            )
        )
    )
    income_total: int = income_row.scalar_one()

    # 口座から引き落とし済みの支出合計（今日以前、プリペイドを除く）
    settled_expense_row = await db.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0))
        .outerjoin(SettlementPeriod, Transaction.settlement_period_id == SettlementPeriod.id)
        .outerjoin(PaymentMethod, Transaction.payment_method_id == PaymentMethod.id)
        .where(
            and_(
                Transaction.account_id == account.id,
                Transaction.type == "expense",
                Transaction.deleted_at.is_(None),
                Transaction.cancelled_at.is_(None),
                or_(
                    Transaction.payment_method_id.is_(None),
                    PaymentMethod.type != "prepaid",
                ),
                or_(
                    and_(
                        Transaction.settlement_period_id.is_not(None),
                        SettlementPeriod.settlement_date <= today,
                    ),
                    and_(
                        Transaction.settlement_period_id.is_(None),
                        Transaction.transaction_date <= today,
                    ),
                ),
            )
        )
    )
    settled_expense_total: int = settled_expense_row.scalar_one()

    # 今後の支払い予定額: 明日以降の支出（プリペイドを除く）
    future_payments_row = await db.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0))
        .outerjoin(SettlementPeriod, Transaction.settlement_period_id == SettlementPeriod.id)
        .outerjoin(PaymentMethod, Transaction.payment_method_id == PaymentMethod.id)
        .where(
            and_(
                Transaction.account_id == account.id,
                Transaction.type == "expense",
                Transaction.deleted_at.is_(None),
                Transaction.cancelled_at.is_(None),
                or_(
                    Transaction.payment_method_id.is_(None),
                    PaymentMethod.type != "prepaid",
                ),
                or_(
                    and_(
                        Transaction.settlement_period_id.is_not(None),
                        SettlementPeriod.settlement_date > today,
                    ),
                    and_(
                        Transaction.settlement_period_id.is_(None),
                        Transaction.transaction_date > today,
                    ),
                ),
            )
        )
    )
    future_payments_total: int = future_payments_row.scalar_one()

    # 今後の収入予定額: 明日以降の収入
    future_income_row = await db.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            and_(
                Transaction.account_id == account.id,
                Transaction.type == "income",
                Transaction.transaction_date > today,
                Transaction.deleted_at.is_(None),
                Transaction.cancelled_at.is_(None),
            )
        )
    )
    future_income_total: int = future_income_row.scalar_one()

    current_balance = initial_balance + income_total - settled_expense_total
    actual_balance = current_balance - future_payments_total + future_income_total

    return {
        "current_balance": current_balance,
        "future_payments": future_payments_total,
        "future_income": future_income_total,
        "actual_balance": actual_balance,
    }


async def get_balance_at_month_start(db: AsyncSession, account: Account, month_start: date) -> int:
    """
    指定月の月初時点の口座残高（口座変動ベース）を計算して返す。
    """
    initial_balance = account.initial_balance

    income_row = await db.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            and_(
                Transaction.account_id == account.id,
                Transaction.type == "income",
                Transaction.transaction_date < month_start,
                Transaction.deleted_at.is_(None),
                Transaction.cancelled_at.is_(None),
            )
        )
    )
    income_total: int = income_row.scalar_one()

    expense_row = await db.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0))
        .outerjoin(SettlementPeriod, Transaction.settlement_period_id == SettlementPeriod.id)
        .outerjoin(PaymentMethod, Transaction.payment_method_id == PaymentMethod.id)
        .where(
            and_(
                Transaction.account_id == account.id,
                Transaction.type == "expense",
                Transaction.deleted_at.is_(None),
                Transaction.cancelled_at.is_(None),
                or_(
                    Transaction.payment_method_id.is_(None),
                    PaymentMethod.type != "prepaid",
                ),
                or_(
                    and_(
                        Transaction.settlement_period_id.is_not(None),
                        SettlementPeriod.settlement_date < month_start,
                    ),
                    and_(
                        Transaction.settlement_period_id.is_(None),
                        Transaction.transaction_date < month_start,
                    ),
                ),
            )
        )
    )
    expense_total: int = expense_row.scalar_one()

    return initial_balance + income_total - expense_total


async def calculate_annual_usage(db: AsyncSession, account_id: str) -> list[AnnualUsageItem]:
    """
    年間利用額集計が有効なカードについて、todayを起点に直前の集計開始日〜次の集計開始日前日の利用額を算出する。
    """
    today = today_jst()

    result = await db.execute(
        select(PaymentMethod).where(
            and_(
                PaymentMethod.account_id == account_id,
                PaymentMethod.annual_usage_tracking.is_(True),
                PaymentMethod.annual_usage_start_month.is_not(None),
                PaymentMethod.annual_usage_start_day.is_not(None),
            )
        )
    )
    methods = result.scalars().all()

    items: list[AnnualUsageItem] = []
    for m in methods:
        start_month = m.annual_usage_start_month
        start_day = m.annual_usage_start_day
        assert start_month is not None
        assert start_day is not None

        try:
            this_year_start = date(today.year, start_month, start_day)
        except ValueError:
            last_day = calendar.monthrange(today.year, start_month)[1]
            this_year_start = date(today.year, start_month, min(start_day, last_day))

        if this_year_start <= today:
            period_start = this_year_start
            try:
                period_end_exclusive = date(today.year + 1, start_month, start_day)
            except ValueError:
                last_day = calendar.monthrange(today.year + 1, start_month)[1]
                period_end_exclusive = date(today.year + 1, start_month, min(start_day, last_day))
        else:
            try:
                period_start = date(today.year - 1, start_month, start_day)
            except ValueError:
                last_day = calendar.monthrange(today.year - 1, start_month)[1]
                period_start = date(today.year - 1, start_month, min(start_day, last_day))
            period_end_exclusive = this_year_start

        period_end = period_end_exclusive - timedelta(days=1)

        # 期間内の支出合計を算出（transaction_date ベース）
        amount_row = await db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                and_(
                    Transaction.account_id == account_id,
                    Transaction.type == "expense",
                    Transaction.payment_method_id == m.id,
                    Transaction.transaction_date >= period_start,
                    Transaction.transaction_date < period_end_exclusive,
                    Transaction.deleted_at.is_(None),
                    Transaction.cancelled_at.is_(None),
                )
            )
        )
        total: int = amount_row.scalar_one()

        items.append(
            AnnualUsageItem(
                payment_method_id=m.id,
                payment_method_name=m.name,
                period_start=period_start,
                period_end=period_end,
                total_amount=total,
            )
        )

    return items
