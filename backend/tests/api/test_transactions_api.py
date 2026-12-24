"""/api/accounts/{account_id}/transactions の結合テスト"""

from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (Account, Category, PaymentMethod, SettlementPeriod,
                        Transaction)


@pytest.fixture
def tx_url(account: Account) -> str:
    return f"/api/accounts/{account.id}/transactions"


@pytest.fixture
def payload(today, category: Category) -> dict:
    return {
        "type": "expense",
        "amount": 1_200,
        "category_id": category.id,
        "description": "ランチ",
        "transaction_date": today.isoformat(),
        "status": "confirmed",
    }


class TestCreateTransaction:
    async def test_creates_and_returns_the_transaction(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict
    ) -> None:
        r = await client.post(tx_url, headers=auth_headers, json=payload)
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["amount"] == 1_200
        assert body["description"] == "ランチ"
        assert body["id"]

    async def test_persists_the_transaction(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        db: AsyncSession, account: Account
    ) -> None:
        await client.post(tx_url, headers=auth_headers, json=payload)
        rows = (
            await db.execute(select(Transaction).where(Transaction.account_id == account.id))
        ).scalars().all()
        assert len(rows) == 1

    async def test_cash_expense_has_no_settlement_period(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        cash: PaymentMethod
    ) -> None:
        r = await client.post(
            tx_url, headers=auth_headers, json={**payload, "payment_method_id": cash.id}
        )
        assert r.status_code == 201, r.text
        assert r.json()["settlement_period_id"] is None
        assert r.json()["settlement_year_month"] is None

    async def test_card_expense_is_linked_to_a_settlement_period(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        credit_card: PaymentMethod, db: AsyncSession
    ) -> None:
        # 15日締め・翌月10日払い → 2026-03-05 利用は 2026-04 引き落とし
        r = await client.post(
            tx_url,
            headers=auth_headers,
            json={**payload, "payment_method_id": credit_card.id,
                  "transaction_date": "2026-03-05"},
        )
        assert r.status_code == 201, r.text
        assert r.json()["settlement_year_month"] == "2026-04"

        sp = (
            await db.execute(
                select(SettlementPeriod).where(
                    SettlementPeriod.id == r.json()["settlement_period_id"]
                )
            )
        ).scalar_one()
        assert sp.settlement_date is not None
        assert sp.settlement_date.isoformat() == "2026-04-10"

    async def test_card_expenses_in_one_cycle_share_a_settlement_period(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        credit_card: PaymentMethod, db: AsyncSession
    ) -> None:
        first = await client.post(
            tx_url, headers=auth_headers,
            json={**payload, "payment_method_id": credit_card.id,
                  "transaction_date": "2026-03-05"},
        )
        second = await client.post(
            tx_url, headers=auth_headers,
            json={**payload, "payment_method_id": credit_card.id,
                  "transaction_date": "2026-03-12"},
        )
        assert first.json()["settlement_period_id"] == second.json()["settlement_period_id"]

        periods = (await db.execute(select(SettlementPeriod))).scalars().all()
        assert len(periods) == 1

    async def test_override_year_month_wins_over_auto_calculation(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        credit_card: PaymentMethod
    ) -> None:
        r = await client.post(
            tx_url, headers=auth_headers,
            json={**payload, "payment_method_id": credit_card.id,
                  "transaction_date": "2026-03-05", "override_year_month": "2026-07"},
        )
        assert r.json()["settlement_year_month"] == "2026-07"

    async def test_income_is_never_linked_to_a_settlement_period(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        credit_card: PaymentMethod
    ) -> None:
        r = await client.post(
            tx_url, headers=auth_headers,
            json={**payload, "type": "income", "payment_method_id": credit_card.id},
        )
        assert r.status_code == 201, r.text
        assert r.json()["settlement_period_id"] is None

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("type", "transfer"),        # 許可されない種別
            ("amount", "not-a-number"),
            ("transaction_date", "2026-13-01"),
            ("point_usage", -1),
            ("override_year_month", "2026/07"),
        ],
    )
    async def test_rejects_invalid_payloads(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        field: str, value: object
    ) -> None:
        r = await client.post(tx_url, headers=auth_headers, json={**payload, field: value})
        assert r.status_code == 422

    async def test_rejects_dates_more_than_two_years_away(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict, today
    ) -> None:
        far_future = today.replace(year=today.year + 3)
        r = await client.post(
            tx_url, headers=auth_headers,
            json={**payload, "transaction_date": far_future.isoformat()},
        )
        assert r.status_code == 422


class TestGetTransaction:
    async def test_returns_an_existing_transaction(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        r = await client.get(f"{tx_url}/{created['id']}", headers=auth_headers)
        assert r.status_code == 200
        assert r.json()["id"] == created["id"]

    async def test_returns_404_for_unknown_id(
        self, client: AsyncClient, tx_url: str, auth_headers: dict
    ) -> None:
        r = await client.get(f"{tx_url}/does-not-exist", headers=auth_headers)
        assert r.status_code == 404


class TestUpdateTransaction:
    async def test_applies_a_partial_update(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        r = await client.put(
            f"{tx_url}/{created['id']}", headers=auth_headers, json={"amount": 2_500}
        )
        assert r.status_code == 200, r.text
        assert r.json()["amount"] == 2_500
        assert r.json()["description"] == "ランチ"  # 未指定フィールドは維持される

    async def test_override_year_month_moves_the_settlement_period(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        credit_card: PaymentMethod
    ) -> None:
        # 月末利用が翌々月請求に回ったケース: 自動算出の 2026-04 から 2026-05 へ移す
        created = (
            await client.post(
                tx_url, headers=auth_headers,
                json={**payload, "payment_method_id": credit_card.id,
                      "transaction_date": "2026-03-05"},
            )
        ).json()
        assert created["settlement_year_month"] == "2026-04"

        r = await client.put(
            f"{tx_url}/{created['id']}", headers=auth_headers,
            json={"override_year_month": "2026-05"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["settlement_year_month"] == "2026-05"
        assert r.json()["settlement_period_id"] != created["settlement_period_id"]

    async def test_returns_404_for_unknown_id(
        self, client: AsyncClient, tx_url: str, auth_headers: dict
    ) -> None:
        r = await client.put(f"{tx_url}/does-not-exist", headers=auth_headers, json={"amount": 1})
        assert r.status_code == 404


class TestReconciledSettlementPeriodGuard:
    """照合済みの引き落とし月の集計が変わる作成・更新は allow_reconciled なしでは 409 になる"""

    @pytest.fixture
    def card_payload(self, payload: dict, credit_card: PaymentMethod) -> dict:
        # 15日締め・翌月10日払い → 2026-03-05 利用は 2026-04 引き落とし
        return {**payload, "payment_method_id": credit_card.id, "transaction_date": "2026-03-05"}

    @pytest.fixture
    async def reconciled_tx(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, card_payload: dict
    ) -> dict:
        """2026-04 引落に紐づく取引を作成し、その引き落とし月を照合済みにする"""
        tx = (await client.post(tx_url, headers=auth_headers, json=card_payload)).json()
        r = await client.patch(
            f"{tx_url}/settlement-periods/{tx['settlement_period_id']}",
            headers=auth_headers, json={"reconciled": True},
        )
        assert r.status_code == 200, r.text
        return tx

    async def test_create_into_reconciled_month_is_rejected(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, card_payload: dict,
        reconciled_tx: dict, db: AsyncSession, account: Account
    ) -> None:
        r = await client.post(tx_url, headers=auth_headers, json=card_payload)
        assert r.status_code == 409, r.text
        assert "テストカード 2026年4月引落" in r.json()["detail"]

        rows = (
            await db.execute(select(Transaction).where(Transaction.account_id == account.id))
        ).scalars().all()
        assert len(rows) == 1  # reconciled_tx のみ

    async def test_create_into_reconciled_month_with_allow_flag(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, card_payload: dict,
        reconciled_tx: dict
    ) -> None:
        r = await client.post(
            tx_url, headers=auth_headers, json={**card_payload, "allow_reconciled": True}
        )
        assert r.status_code == 201, r.text
        assert r.json()["settlement_period_id"] == reconciled_tx["settlement_period_id"]

    async def test_create_into_unreconciled_month_is_allowed(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, card_payload: dict,
        reconciled_tx: dict
    ) -> None:
        r = await client.post(
            tx_url, headers=auth_headers, json={**card_payload, "override_year_month": "2026-05"}
        )
        assert r.status_code == 201, r.text

    @pytest.mark.parametrize(
        "change",
        [
            {"amount": 9_999},
            {"point_usage": 100},
            {"status": "pending"},
            {"override_year_month": "2026-05"},  # 照合済みの月から移動
        ],
    )
    async def test_update_changing_reconciled_total_is_rejected(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, reconciled_tx: dict,
        change: dict
    ) -> None:
        r = await client.put(f"{tx_url}/{reconciled_tx['id']}", headers=auth_headers, json=change)
        assert r.status_code == 409, r.text

        r = await client.put(
            f"{tx_url}/{reconciled_tx['id']}", headers=auth_headers,
            json={**change, "allow_reconciled": True},
        )
        assert r.status_code == 200, r.text

    async def test_update_moving_out_to_cash_is_rejected(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, reconciled_tx: dict,
        cash: PaymentMethod
    ) -> None:
        r = await client.put(
            f"{tx_url}/{reconciled_tx['id']}", headers=auth_headers,
            json={"payment_method_id": cash.id},
        )
        assert r.status_code == 409, r.text

    async def test_update_moving_into_reconciled_month_is_rejected(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, card_payload: dict,
        reconciled_tx: dict
    ) -> None:
        other = (
            await client.post(
                tx_url, headers=auth_headers,
                json={**card_payload, "override_year_month": "2026-05"},
            )
        ).json()
        r = await client.put(
            f"{tx_url}/{other['id']}", headers=auth_headers,
            json={"override_year_month": "2026-04"},
        )
        assert r.status_code == 409, r.text

    async def test_update_not_affecting_total_is_allowed(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, reconciled_tx: dict
    ) -> None:
        # 説明の変更や、同じ引き落とし月の中での利用日の変更は集計を変えない
        r = await client.put(
            f"{tx_url}/{reconciled_tx['id']}", headers=auth_headers,
            json={"description": "ディナー", "transaction_date": "2026-03-10",
                  "amount": reconciled_tx["amount"]},
        )
        assert r.status_code == 200, r.text
        assert r.json()["settlement_period_id"] == reconciled_tx["settlement_period_id"]

    async def test_update_of_cancelled_transaction_is_allowed(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, reconciled_tx: dict
    ) -> None:
        await client.post(f"{tx_url}/{reconciled_tx['id']}/cancel", headers=auth_headers)
        r = await client.put(
            f"{tx_url}/{reconciled_tx['id']}", headers=auth_headers, json={"amount": 9_999}
        )
        assert r.status_code == 200, r.text


class TestDeleteAndRestore:
    async def test_delete_is_a_soft_delete(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        db: AsyncSession
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        assert (
            await client.delete(f"{tx_url}/{created['id']}", headers=auth_headers)
        ).status_code == 204

        row = (
            await db.execute(select(Transaction).where(Transaction.id == created["id"]))
        ).scalar_one()
        assert row.deleted_at is not None  # 物理削除されていない

    async def test_deleted_transaction_is_not_retrievable(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        await client.delete(f"{tx_url}/{created['id']}", headers=auth_headers)
        r = await client.get(f"{tx_url}/{created['id']}", headers=auth_headers)
        assert r.status_code == 404

    async def test_restore_brings_it_back(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        await client.delete(f"{tx_url}/{created['id']}", headers=auth_headers)

        r = await client.post(f"{tx_url}/{created['id']}/restore", headers=auth_headers)
        assert r.status_code == 200, r.text
        assert (
            await client.get(f"{tx_url}/{created['id']}", headers=auth_headers)
        ).status_code == 200


class TestCancelAndUncancel:
    async def test_cancel_marks_the_transaction(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        db: AsyncSession
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        r = await client.post(f"{tx_url}/{created['id']}/cancel", headers=auth_headers)
        assert r.status_code == 200, r.text

        row = (
            await db.execute(select(Transaction).where(Transaction.id == created["id"]))
        ).scalar_one()
        assert row.cancelled_at is not None

    async def test_cancelled_transaction_is_still_listed(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict, today
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        await client.post(f"{tx_url}/{created['id']}/cancel", headers=auth_headers)

        r = await client.get(
            tx_url, headers=auth_headers, params={"month": today.strftime("%Y-%m")}
        )
        assert r.status_code == 200
        assert any(t["id"] == created["id"] for t in r.json())

    async def test_cancel_is_excluded_from_balance(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        account: Account, cash: PaymentMethod
    ) -> None:
        created = (
            await client.post(
                tx_url, headers=auth_headers, json={**payload, "payment_method_id": cash.id}
            )
        ).json()
        before = (
            await client.get(f"/api/accounts/{account.id}/balance", headers=auth_headers)
        ).json()

        await client.post(f"{tx_url}/{created['id']}/cancel", headers=auth_headers)
        after = (
            await client.get(f"/api/accounts/{account.id}/balance", headers=auth_headers)
        ).json()
        assert after["current_balance"] == before["current_balance"] + 1_200

    async def test_uncancel_reverts_it(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict,
        db: AsyncSession
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        await client.post(f"{tx_url}/{created['id']}/cancel", headers=auth_headers)
        r = await client.post(f"{tx_url}/{created['id']}/uncancel", headers=auth_headers)
        assert r.status_code == 200

        row = (
            await db.execute(select(Transaction).where(Transaction.id == created["id"]))
        ).scalar_one()
        assert row.cancelled_at is None


class TestListTransactions:
    async def test_lists_transactions_of_the_requested_month(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict, today
    ) -> None:
        await client.post(tx_url, headers=auth_headers, json=payload)
        r = await client.get(
            tx_url, headers=auth_headers, params={"month": today.strftime("%Y-%m")}
        )
        assert r.status_code == 200, r.text
        assert len(r.json()) == 1

    async def test_excludes_other_months(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict, today
    ) -> None:
        await client.post(tx_url, headers=auth_headers, json=payload)
        other_month = (today.replace(day=1) - timedelta(days=45)).strftime("%Y-%m")
        r = await client.get(tx_url, headers=auth_headers, params={"month": other_month})
        assert r.json() == []

    async def test_excludes_soft_deleted_transactions(
        self, client: AsyncClient, tx_url: str, auth_headers: dict, payload: dict, today
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        await client.delete(f"{tx_url}/{created['id']}", headers=auth_headers)
        r = await client.get(
            tx_url, headers=auth_headers, params={"month": today.strftime("%Y-%m")}
        )
        assert r.json() == []

    async def test_rejects_malformed_month(
        self, client: AsyncClient, tx_url: str, auth_headers: dict
    ) -> None:
        r = await client.get(tx_url, headers=auth_headers, params={"month": "2026"})
        assert r.status_code == 422


class TestAccountIsolation:
    async def test_user_cannot_read_an_account_they_do_not_belong_to(
        self, client: AsyncClient, tx_url: str, other_auth_headers: dict, today
    ) -> None:
        r = await client.get(
            tx_url, headers=other_auth_headers, params={"month": today.strftime("%Y-%m")}
        )
        assert r.status_code == 404

    async def test_user_cannot_write_to_an_account_they_do_not_belong_to(
        self, client: AsyncClient, tx_url: str, other_auth_headers: dict, payload: dict
    ) -> None:
        r = await client.post(tx_url, headers=other_auth_headers, json=payload)
        assert r.status_code == 404

    async def test_unknown_account_returns_404(
        self, client: AsyncClient, auth_headers: dict, today
    ) -> None:
        r = await client.get(
            "/api/accounts/no-such-account/transactions",
            headers=auth_headers,
            params={"month": today.strftime("%Y-%m")},
        )
        assert r.status_code == 404

    async def test_requires_authentication(self, client: AsyncClient, tx_url: str, today) -> None:
        r = await client.get(tx_url, params={"month": today.strftime("%Y-%m")})
        assert r.status_code == 401
