"""app.services.balance_calculator の結合テスト（実 SQL を発行する）

残高は「今日」を基準に確定分と予定分を切り分けるため、テストは today_jst()
からの相対日付で組み立てて日付依存で壊れないようにする。
"""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (Account, PaymentMethod, SettlementPeriod, Transaction,
                        User)
from app.services.balance_calculator import (calculate_annual_usage,
                                             calculate_balance,
                                             get_balance_at_month_start)


@pytest.fixture
def add_tx(db: AsyncSession, user: User, account: Account):
    """取引を1件追加するヘルパー"""

    def _add(
        *,
        type_: str,
        amount: int,
        tx_date: date,
        settlement_period: SettlementPeriod | None = None,
        payment_method: PaymentMethod | None = None,
        deleted: bool = False,
        cancelled: bool = False,
    ) -> Transaction:
        now = datetime.now(timezone.utc)
        tx = Transaction(
            user_id=user.id,
            account_id=account.id,
            type=type_,
            amount=amount,
            transaction_date=tx_date,
            settlement_period_id=settlement_period.id if settlement_period else None,
            payment_method_id=payment_method.id if payment_method else None,
            deleted_at=now if deleted else None,
            cancelled_at=now if cancelled else None,
        )
        db.add(tx)
        return tx

    return _add


@pytest.fixture
def add_period(db: AsyncSession, account: Account, credit_card: PaymentMethod):
    """引き落とし期間を1件追加するヘルパー

    year_month は (account, payment_method) 内で一意のため、同一テスト内では異なる月の settlement_date を渡すこと。
    """

    def _add(settlement_date: date) -> SettlementPeriod:
        sp = SettlementPeriod(
            account_id=account.id,
            payment_method_id=credit_card.id,
            year_month=f"{settlement_date.year}-{settlement_date.month:02d}",
            settlement_date=settlement_date,
        )
        db.add(sp)
        return sp

    return _add


class TestCalculateBalance:
    async def test_empty_account_returns_initial_balance(
        self, db: AsyncSession, account: Account
    ) -> None:
        result = await calculate_balance(db, account)
        assert result == {
            "current_balance": 100_000,
            "future_payments": 0,
            "future_income": 0,
            "actual_balance": 100_000,
        }

    async def test_past_income_increases_current_balance(
        self, db: AsyncSession, account: Account, add_tx, today: date
    ) -> None:
        add_tx(type_="income", amount=50_000, tx_date=today - timedelta(days=1))
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 150_000

    async def test_income_dated_today_is_already_counted(
        self, db: AsyncSession, account: Account, add_tx, today: date
    ) -> None:
        add_tx(type_="income", amount=50_000, tx_date=today)
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 150_000
        assert result["future_income"] == 0

    async def test_future_income_is_not_in_current_balance(
        self, db: AsyncSession, account: Account, add_tx, today: date
    ) -> None:
        add_tx(type_="income", amount=50_000, tx_date=today + timedelta(days=1))
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 100_000
        assert result["future_income"] == 50_000
        assert result["actual_balance"] == 150_000

    async def test_immediate_expense_reduces_current_balance(
        self, db: AsyncSession, account: Account, add_tx, cash: PaymentMethod, today: date
    ) -> None:
        add_tx(type_="expense", amount=3_000, tx_date=today, payment_method=cash)
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 97_000
        assert result["future_payments"] == 0

    async def test_future_cash_expense_counts_as_future_payment(
        self, db: AsyncSession, account: Account, add_tx, cash: PaymentMethod, today: date
    ) -> None:
        add_tx(type_="expense", amount=3_000, tx_date=today + timedelta(days=5), payment_method=cash)
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 100_000
        assert result["future_payments"] == 3_000
        assert result["actual_balance"] == 97_000

    async def test_settled_card_expense_reduces_current_balance(
        self, db: AsyncSession, account: Account, add_tx, add_period,
        credit_card: PaymentMethod, today: date
    ) -> None:
        # 引き落とし済み（settlement_date <= today）のカード利用は口座から出ている
        sp = add_period(today - timedelta(days=10))
        await db.flush()
        add_tx(type_="expense", amount=20_000, tx_date=today - timedelta(days=40),
               settlement_period=sp, payment_method=credit_card)
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 80_000
        assert result["future_payments"] == 0

    async def test_pending_card_expense_is_a_future_payment(
        self, db: AsyncSession, account: Account, add_tx, add_period,
        credit_card: PaymentMethod, today: date
    ) -> None:
        # カード利用日は過去でも、引き落とし日が未来なら口座はまだ減っていない
        sp = add_period(today + timedelta(days=20))
        await db.flush()
        add_tx(type_="expense", amount=20_000, tx_date=today - timedelta(days=5),
               settlement_period=sp, payment_method=credit_card)
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 100_000
        assert result["future_payments"] == 20_000
        assert result["actual_balance"] == 80_000

    async def test_deleted_transactions_are_excluded(
        self, db: AsyncSession, account: Account, add_tx, cash: PaymentMethod, today: date
    ) -> None:
        add_tx(type_="expense", amount=9_999, tx_date=today, payment_method=cash, deleted=True)
        add_tx(type_="income", amount=9_999, tx_date=today, deleted=True)
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 100_000

    async def test_cancelled_transactions_are_excluded(
        self, db: AsyncSession, account: Account, add_tx, cash: PaymentMethod, today: date
    ) -> None:
        add_tx(type_="expense", amount=9_999, tx_date=today, payment_method=cash, cancelled=True)
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 100_000

    async def test_prepaid_expenses_are_excluded_from_account_balance(
        self, db: AsyncSession, account: Account, add_tx, today: date
    ) -> None:
        # プリペイドはチャージ時点で口座から出ているため、利用時には口座残高を動かさない
        prepaid = PaymentMethod(account_id=account.id, name="プリペイド", type="prepaid")
        db.add(prepaid)
        await db.flush()
        add_tx(type_="expense", amount=5_000, tx_date=today, payment_method=prepaid)
        add_tx(type_="expense", amount=5_000, tx_date=today + timedelta(days=3), payment_method=prepaid)
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 100_000
        assert result["future_payments"] == 0

    async def test_expense_without_payment_method_is_counted(
        self, db: AsyncSession, account: Account, add_tx, today: date
    ) -> None:
        add_tx(type_="expense", amount=1_500, tx_date=today)
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 98_500

    async def test_other_accounts_are_isolated(
        self, db: AsyncSession, account: Account, user: User, add_tx, today: date
    ) -> None:
        other = Account(name="別口座", initial_balance=0)
        db.add(other)
        await db.flush()
        db.add(Transaction(user_id=user.id, account_id=other.id, type="income",
                           amount=777_000, transaction_date=today))
        await db.flush()
        result = await calculate_balance(db, account)
        assert result["current_balance"] == 100_000

    async def test_actual_balance_is_consistent_with_components(
        self, db: AsyncSession, account: Account, add_tx, add_period,
        credit_card: PaymentMethod, cash: PaymentMethod, today: date
    ) -> None:
        sp = add_period(today + timedelta(days=15))
        await db.flush()
        add_tx(type_="income", amount=30_000, tx_date=today - timedelta(days=2))
        add_tx(type_="income", amount=10_000, tx_date=today + timedelta(days=2))
        add_tx(type_="expense", amount=4_000, tx_date=today, payment_method=cash)
        add_tx(type_="expense", amount=12_000, tx_date=today - timedelta(days=3),
               settlement_period=sp, payment_method=credit_card)
        await db.flush()
        r = await calculate_balance(db, account)
        assert r["actual_balance"] == (
            r["current_balance"] - r["future_payments"] + r["future_income"]
        )
        assert r["current_balance"] == 100_000 + 30_000 - 4_000
        assert r["future_payments"] == 12_000
        assert r["future_income"] == 10_000


class TestGetBalanceAtMonthStart:
    async def test_returns_initial_balance_when_no_history(
        self, db: AsyncSession, account: Account
    ) -> None:
        assert await get_balance_at_month_start(db, account, date(2026, 3, 1)) == 100_000

    async def test_counts_only_strictly_earlier_transactions(
        self, db: AsyncSession, account: Account, add_tx
    ) -> None:
        month_start = date(2026, 3, 1)
        add_tx(type_="income", amount=10_000, tx_date=date(2026, 2, 28))
        add_tx(type_="income", amount=99_000, tx_date=month_start)  # 月初当日は含めない
        await db.flush()
        assert await get_balance_at_month_start(db, account, month_start) == 110_000

    async def test_excludes_card_expense_settled_after_month_start(
        self, db: AsyncSession, account: Account, add_tx, add_period,
        credit_card: PaymentMethod
    ) -> None:
        month_start = date(2026, 3, 1)
        sp = add_period(date(2026, 3, 10))
        await db.flush()
        add_tx(type_="expense", amount=20_000, tx_date=date(2026, 2, 1),
               settlement_period=sp, payment_method=credit_card)
        await db.flush()
        assert await get_balance_at_month_start(db, account, month_start) == 100_000

    async def test_includes_card_expense_settled_before_month_start(
        self, db: AsyncSession, account: Account, add_tx, add_period,
        credit_card: PaymentMethod
    ) -> None:
        month_start = date(2026, 3, 1)
        sp = add_period(date(2026, 2, 10))
        await db.flush()
        add_tx(type_="expense", amount=20_000, tx_date=date(2026, 1, 1),
               settlement_period=sp, payment_method=credit_card)
        await db.flush()
        assert await get_balance_at_month_start(db, account, month_start) == 80_000

    async def test_excludes_deleted_and_cancelled(
        self, db: AsyncSession, account: Account, add_tx
    ) -> None:
        month_start = date(2026, 3, 1)
        add_tx(type_="income", amount=5_000, tx_date=date(2026, 1, 5), deleted=True)
        add_tx(type_="income", amount=5_000, tx_date=date(2026, 1, 5), cancelled=True)
        await db.flush()
        assert await get_balance_at_month_start(db, account, month_start) == 100_000


class TestCalculateAnnualUsage:
    async def test_returns_nothing_when_tracking_disabled(
        self, db: AsyncSession, account: Account, credit_card: PaymentMethod
    ) -> None:
        assert await calculate_annual_usage(db, account.id) == []

    async def test_period_covers_one_year_from_start_day(
        self, db: AsyncSession, account: Account, credit_card: PaymentMethod, today: date
    ) -> None:
        credit_card.annual_usage_tracking = True
        credit_card.annual_usage_start_month = 4
        credit_card.annual_usage_start_day = 1
        await db.flush()

        items = await calculate_annual_usage(db, account.id)
        assert len(items) == 1
        item = items[0]
        assert item.payment_method_id == credit_card.id
        assert item.period_start <= today <= item.period_end
        assert (item.period_start.month, item.period_start.day) == (4, 1)
        assert item.period_end.year - item.period_start.year == 1

    async def test_sums_only_expenses_inside_the_period(
        self, db: AsyncSession, account: Account, credit_card: PaymentMethod,
        add_tx, today: date
    ) -> None:
        credit_card.annual_usage_tracking = True
        credit_card.annual_usage_start_month = today.month
        credit_card.annual_usage_start_day = 1
        await db.flush()

        period_start = date(today.year, today.month, 1)
        add_tx(type_="expense", amount=8_000, tx_date=period_start, payment_method=credit_card)
        add_tx(type_="expense", amount=1_000,
               tx_date=period_start - timedelta(days=1), payment_method=credit_card)
        add_tx(type_="income", amount=9_000, tx_date=period_start, payment_method=credit_card)
        await db.flush()

        items = await calculate_annual_usage(db, account.id)
        assert items[0].total_amount == 8_000

    async def test_excludes_deleted_and_cancelled(
        self, db: AsyncSession, account: Account, credit_card: PaymentMethod,
        add_tx, today: date
    ) -> None:
        credit_card.annual_usage_tracking = True
        credit_card.annual_usage_start_month = today.month
        credit_card.annual_usage_start_day = 1
        await db.flush()

        tx_date = date(today.year, today.month, 1)
        add_tx(type_="expense", amount=8_000, tx_date=tx_date,
               payment_method=credit_card, deleted=True)
        add_tx(type_="expense", amount=8_000, tx_date=tx_date,
               payment_method=credit_card, cancelled=True)
        await db.flush()
        items = await calculate_annual_usage(db, account.id)
        assert items[0].total_amount == 0

    async def test_start_day_is_clamped_for_short_months(
        self, db: AsyncSession, account: Account, credit_card: PaymentMethod
    ) -> None:
        # 2月31日は存在しないため末日にクランプされる（例外を投げない）
        credit_card.annual_usage_tracking = True
        credit_card.annual_usage_start_month = 2
        credit_card.annual_usage_start_day = 31
        await db.flush()

        items = await calculate_annual_usage(db, account.id)
        assert len(items) == 1
        assert items[0].period_start.month == 2
        assert items[0].period_start.day in (28, 29)
