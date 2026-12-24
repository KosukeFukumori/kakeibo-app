"""/api/accounts/{account_id}/settlements の結合テスト"""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, Category, PaymentMethod, SettlementPeriod


@pytest.fixture
def tx_url(account: Account) -> str:
    return f"/api/accounts/{account.id}/transactions"


@pytest.fixture
def settlements_url(account: Account) -> str:
    return f"/api/accounts/{account.id}/settlements"


@pytest.fixture
def card_payload(category: Category, credit_card: PaymentMethod) -> dict:
    """15日締め・翌月10日払いのカード払い（2026-03-05 利用 → 2026-04 引き落とし）"""
    return {
        "type": "expense",
        "amount": 3_000,
        "category_id": category.id,
        "payment_method_id": credit_card.id,
        "description": "カード払い",
        "transaction_date": "2026-03-05",
        "status": "confirmed",
    }


class TestListSettlements:
    async def test_lists_a_cycle_that_has_transactions(
        self, client: AsyncClient, tx_url: str, settlements_url: str,
        auth_headers: dict, card_payload: dict
    ) -> None:
        await client.post(tx_url, headers=auth_headers, json=card_payload)

        r = await client.get(
            settlements_url, headers=auth_headers, params={"reconciled": "false"}
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert len(body) == 1
        assert body[0]["total_amount"] == 3_000

    async def test_omits_a_cycle_whose_transactions_were_all_deleted(
        self, client: AsyncClient, tx_url: str, settlements_url: str,
        auth_headers: dict, card_payload: dict
    ) -> None:
        created = await client.post(tx_url, headers=auth_headers, json=card_payload)
        await client.delete(
            f"{tx_url}/{created.json()['id']}", headers=auth_headers
        )

        r = await client.get(
            settlements_url, headers=auth_headers, params={"reconciled": "false"}
        )
        assert r.status_code == 200, r.text
        assert r.json() == []


class TestOrphanedSettlementPeriodCleanup:
    async def test_deletes_the_old_cycle_when_its_last_transaction_moves(
        self, client: AsyncClient, tx_url: str, auth_headers: dict,
        card_payload: dict, db: AsyncSession
    ) -> None:
        created = await client.post(tx_url, headers=auth_headers, json=card_payload)
        old_period_id = created.json()["settlement_period_id"]

        moved = await client.put(
            f"{tx_url}/{created.json()['id']}",
            headers=auth_headers,
            json={"override_year_month": "2026-07"},
        )
        assert moved.status_code == 200, moved.text
        assert moved.json()["settlement_period_id"] != old_period_id

        periods = (await db.execute(select(SettlementPeriod))).scalars().all()
        assert [sp.year_month for sp in periods] == ["2026-07"]

    async def test_keeps_the_old_cycle_when_other_transactions_remain(
        self, client: AsyncClient, tx_url: str, auth_headers: dict,
        card_payload: dict, db: AsyncSession
    ) -> None:
        first = await client.post(tx_url, headers=auth_headers, json=card_payload)
        await client.post(tx_url, headers=auth_headers, json=card_payload)
        old_period_id = first.json()["settlement_period_id"]

        await client.put(
            f"{tx_url}/{first.json()['id']}",
            headers=auth_headers,
            json={"override_year_month": "2026-07"},
        )

        remaining = (
            await db.execute(
                select(SettlementPeriod).where(SettlementPeriod.id == old_period_id)
            )
        ).scalar_one_or_none()
        assert remaining is not None

    async def test_keeps_the_cycle_when_its_transaction_is_only_soft_deleted(
        self, client: AsyncClient, tx_url: str, auth_headers: dict,
        card_payload: dict, db: AsyncSession
    ) -> None:
        created = await client.post(tx_url, headers=auth_headers, json=card_payload)
        period_id = created.json()["settlement_period_id"]

        await client.delete(f"{tx_url}/{created.json()['id']}", headers=auth_headers)
        restored = await client.post(
            f"{tx_url}/{created.json()['id']}/restore", headers=auth_headers
        )
        assert restored.status_code == 200, restored.text
        assert restored.json()["settlement_period_id"] == period_id

        period = (
            await db.execute(
                select(SettlementPeriod).where(SettlementPeriod.id == period_id)
            )
        ).scalar_one_or_none()
        assert period is not None
