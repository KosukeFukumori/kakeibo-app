"""month クエリパラメータの検証の結合テスト

形式は合っているが範囲外の月（2026-13 など）を渡したときに、date() の ValueError が 500 として外に出ていないことを確かめる。
月を受け取るエンドポイントはいずれも app.utils.date_utils の parse_month を通るため、まとめて検証する。
"""

import pytest
from httpx import AsyncClient

from app.models import Account, PaymentMethod

# (パス, 月以外に必要なクエリ)
MONTH_ENDPOINTS = [
    ("/balance/at-month-start", {}),
    ("/reports/monthly-summary", {}),
    ("/reports/monthly-overview", {}),
    ("/transactions", {}),
    ("/settlements", {}),
    ("/recurring-reminder/status", {}),
    ("/monthly-generate/preview", {}),
]

OUT_OF_RANGE_MONTHS = ["2026-13", "2026-00", "2026-99", "0000-01", "3000-01"]

# /settlements はクレジットカードが 1 件も無いと月を解析する前に空配列を返すため、
# 検証の経路に入るよう credit_card フィクスチャを要求する。


@pytest.mark.parametrize(("path", "extra"), MONTH_ENDPOINTS)
@pytest.mark.parametrize("month", OUT_OF_RANGE_MONTHS)
class TestOutOfRangeMonth:
    async def test_returns_422_not_500(
        self, client: AsyncClient, account: Account, auth_headers: dict,
        credit_card: PaymentMethod, path: str, extra: dict, month: str,
    ) -> None:
        r = await client.get(
            f"/api/accounts/{account.id}{path}",
            headers=auth_headers,
            params={"month": month, **extra},
        )
        assert r.status_code == 422, f"{path} month={month}: {r.status_code} {r.text}"


@pytest.mark.parametrize(("path", "extra"), MONTH_ENDPOINTS)
class TestMalformedMonth:
    async def test_still_returns_422(
        self, client: AsyncClient, account: Account, auth_headers: dict,
        credit_card: PaymentMethod, path: str, extra: dict,
    ) -> None:
        r = await client.get(
            f"/api/accounts/{account.id}{path}",
            headers=auth_headers,
            params={"month": "not-a-month", **extra},
        )
        assert r.status_code == 422, f"{path}: {r.status_code} {r.text}"


@pytest.mark.parametrize(("path", "extra"), MONTH_ENDPOINTS)
class TestValidMonth:
    async def test_accepts_normal_month(
        self, client: AsyncClient, account: Account, auth_headers: dict,
        credit_card: PaymentMethod, path: str, extra: dict,
    ) -> None:
        r = await client.get(
            f"/api/accounts/{account.id}{path}",
            headers=auth_headers,
            params={"month": "2026-12", **extra},
        )
        assert r.status_code == 200, f"{path}: {r.status_code} {r.text}"

    @pytest.mark.parametrize("month", ["1900-01", "2999-12"])
    async def test_accepts_boundary_months_without_overflow(
        self, client: AsyncClient, account: Account, auth_headers: dict,
        credit_card: PaymentMethod, path: str, extra: dict, month: str,
    ) -> None:
        """集計で前後の月へシフトする経路があるため、受け付ける範囲の端でも 500 にならないことを見る"""
        r = await client.get(
            f"/api/accounts/{account.id}{path}",
            headers=auth_headers,
            params={"month": month, **extra},
        )
        assert r.status_code == 200, f"{path} month={month}: {r.status_code} {r.text}"
