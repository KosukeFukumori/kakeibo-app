"""月次レポート（monthly-summary / monthly-overview）の結合テスト"""

from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, Category, PaymentMethod, Transaction, User

MONTH = "2026-03"


@pytest.fixture
def reports_url(account: Account) -> str:
    return f"/api/accounts/{account.id}/reports"


@pytest.fixture
async def month_data(
    db: AsyncSession, user: User, account: Account, category: Category, cash: PaymentMethod
) -> None:
    """2026-03 に収入2件・支出3件、隣接月に各1件ずつ"""

    def tx(type_: str, amount: int, day: date, *, pm: PaymentMethod | None = cash,
           deleted: bool = False, cancelled: bool = False) -> None:
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        db.add(Transaction(
            user_id=user.id, account_id=account.id, type=type_, amount=amount,
            transaction_date=day, category_id=category.id,
            payment_method_id=pm.id if pm else None,
            deleted_at=now if deleted else None,
            cancelled_at=now if cancelled else None,
        ))

    tx("income", 300_000, date(2026, 3, 25))
    tx("income", 20_000, date(2026, 3, 10))
    tx("expense", 50_000, date(2026, 3, 1))
    tx("expense", 30_000, date(2026, 3, 15))
    tx("expense", 20_000, date(2026, 3, 31))
    # 集計対象外
    tx("expense", 999_999, date(2026, 2, 28))
    tx("expense", 999_999, date(2026, 4, 1))
    tx("expense", 111_111, date(2026, 3, 5), deleted=True)
    tx("expense", 222_222, date(2026, 3, 6), cancelled=True)
    await db.commit()


class TestMonthlySummary:
    async def test_totals_income_and_expense(
        self, client: AsyncClient, reports_url: str, auth_headers: dict, month_data
    ) -> None:
        r = await client.get(
            f"{reports_url}/monthly-summary", headers=auth_headers, params={"month": MONTH}
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["income_total"] == 320_000
        assert body["expense_total"] == 100_000
        assert body["balance"] == 220_000
        assert body["month"] == MONTH

    async def test_includes_month_boundary_days(
        self, client: AsyncClient, reports_url: str, auth_headers: dict, month_data
    ) -> None:
        """月初(3/1)と月末(3/31)の取引がどちらも含まれること"""
        r = await client.get(
            f"{reports_url}/monthly-summary", headers=auth_headers, params={"month": MONTH}
        )
        # 3/1 の 50,000 と 3/31 の 20,000 を含めて 100,000
        assert r.json()["expense_total"] == 100_000

    async def test_excludes_adjacent_months(
        self, client: AsyncClient, reports_url: str, auth_headers: dict, month_data
    ) -> None:
        r = await client.get(
            f"{reports_url}/monthly-summary", headers=auth_headers, params={"month": MONTH}
        )
        assert r.json()["expense_total"] < 999_999

    async def test_excludes_deleted_and_cancelled(
        self, client: AsyncClient, reports_url: str, auth_headers: dict, month_data
    ) -> None:
        r = await client.get(
            f"{reports_url}/monthly-summary", headers=auth_headers, params={"month": MONTH}
        )
        assert r.json()["expense_total"] == 100_000

    async def test_excludes_prepaid_payments(
        self, client: AsyncClient, reports_url: str, auth_headers: dict,
        db: AsyncSession, user: User, account: Account, category: Category, month_data
    ) -> None:
        prepaid = PaymentMethod(account_id=account.id, name="プリペイド", type="prepaid")
        db.add(prepaid)
        await db.flush()
        db.add(Transaction(
            user_id=user.id, account_id=account.id, type="expense", amount=7_777,
            transaction_date=date(2026, 3, 12), category_id=category.id,
            payment_method_id=prepaid.id,
        ))
        await db.commit()

        r = await client.get(
            f"{reports_url}/monthly-summary", headers=auth_headers, params={"month": MONTH}
        )
        assert r.json()["expense_total"] == 100_000

    async def test_empty_month_returns_zeros(
        self, client: AsyncClient, reports_url: str, auth_headers: dict
    ) -> None:
        r = await client.get(
            f"{reports_url}/monthly-summary", headers=auth_headers, params={"month": "2026-07"}
        )
        assert r.json() == {
            "month": "2026-07", "income_total": 0, "expense_total": 0, "balance": 0
        }

    async def test_rejects_malformed_month(
        self, client: AsyncClient, reports_url: str, auth_headers: dict
    ) -> None:
        r = await client.get(
            f"{reports_url}/monthly-summary", headers=auth_headers, params={"month": "March"}
        )
        assert r.status_code == 422

    async def test_requires_month_parameter(
        self, client: AsyncClient, reports_url: str, auth_headers: dict
    ) -> None:
        r = await client.get(f"{reports_url}/monthly-summary", headers=auth_headers)
        assert r.status_code == 422


class TestMonthlyOverview:
    async def test_returns_totals_and_counts(
        self, client: AsyncClient, reports_url: str, auth_headers: dict, month_data
    ) -> None:
        r = await client.get(
            f"{reports_url}/monthly-overview", headers=auth_headers, params={"month": MONTH}
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["income_total"] == 320_000
        assert body["expense_total"] == 100_000
        assert body["income_transaction_count"] == 2
        assert body["expense_transaction_count"] == 3
        assert body["transaction_count"] == 5

    async def test_breaks_down_expenses_by_category(
        self, client: AsyncClient, reports_url: str, auth_headers: dict, month_data
    ) -> None:
        r = await client.get(
            f"{reports_url}/monthly-overview", headers=auth_headers, params={"month": MONTH}
        )
        breakdown = r.json()["expense_by_category"]
        assert len(breakdown) == 1
        assert breakdown[0]["category_name"] == "食費"
        assert breakdown[0]["total_amount"] == 100_000
        assert breakdown[0]["transaction_count"] == 3

    async def test_category_breakdown_sums_to_total(
        self, client: AsyncClient, reports_url: str, auth_headers: dict, month_data
    ) -> None:
        body = (
            await client.get(
                f"{reports_url}/monthly-overview", headers=auth_headers, params={"month": MONTH}
            )
        ).json()
        assert sum(i["total_amount"] for i in body["expense_by_category"]) == body["expense_total"]
        assert sum(i["total_amount"] for i in body["income_by_category"]) == body["income_total"]

    async def test_daily_summaries_cover_transaction_days(
        self, client: AsyncClient, reports_url: str, auth_headers: dict, month_data
    ) -> None:
        body = (
            await client.get(
                f"{reports_url}/monthly-overview", headers=auth_headers, params={"month": MONTH}
            )
        ).json()
        assert sum(d["expense_total"] for d in body["daily_summaries"]) == 100_000

    async def test_monthly_trend_is_returned(
        self, client: AsyncClient, reports_url: str, auth_headers: dict, month_data
    ) -> None:
        body = (
            await client.get(
                f"{reports_url}/monthly-overview", headers=auth_headers, params={"month": MONTH}
            )
        ).json()
        assert len(body["monthly_trend"]) == 6  # 当月を含む直近6ヶ月
        assert body["monthly_trend"][-1]["month"] == MONTH

    async def test_average_months_parameter_is_reflected(
        self, client: AsyncClient, reports_url: str, auth_headers: dict, month_data
    ) -> None:
        r = await client.get(
            f"{reports_url}/monthly-overview",
            headers=auth_headers,
            params={"month": MONTH, "average_months": 6},
        )
        assert r.json()["expense_average_months"] == 6

    @pytest.mark.parametrize("average_months", [0, 13])
    async def test_rejects_out_of_range_average_months(
        self, client: AsyncClient, reports_url: str, auth_headers: dict, average_months: int
    ) -> None:
        r = await client.get(
            f"{reports_url}/monthly-overview",
            headers=auth_headers,
            params={"month": MONTH, "average_months": average_months},
        )
        assert r.status_code == 422

    async def test_requires_read_scope(
        self, client: AsyncClient, reports_url: str, make_api_key
    ) -> None:
        raw = await make_api_key("settings:read")
        r = await client.get(
            f"{reports_url}/monthly-summary",
            headers={"Authorization": f"Bearer {raw}"},
            params={"month": MONTH},
        )
        assert r.status_code == 403
