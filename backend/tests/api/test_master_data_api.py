"""カテゴリ・支払い方法（マスターデータ）の結合テスト"""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, Category, PaymentMethod


@pytest.fixture
def categories_url(account: Account) -> str:
    return f"/api/accounts/{account.id}/categories"


@pytest.fixture
def methods_url(account: Account) -> str:
    return f"/api/accounts/{account.id}/payment-methods"


class TestCategoryCrud:
    async def test_lists_categories_of_the_account(
        self, client: AsyncClient, categories_url: str, auth_headers: dict, category: Category
    ) -> None:
        r = await client.get(categories_url, headers=auth_headers)
        assert r.status_code == 200
        assert [c["name"] for c in r.json()] == ["食費"]

    async def test_creates_a_category(
        self, client: AsyncClient, categories_url: str, auth_headers: dict
    ) -> None:
        r = await client.post(categories_url, headers=auth_headers, json={"name": "交通費"})
        assert r.status_code == 201, r.text
        assert r.json()["name"] == "交通費"

    async def test_updates_a_category(
        self, client: AsyncClient, categories_url: str, auth_headers: dict, category: Category
    ) -> None:
        r = await client.put(
            f"{categories_url}/{category.id}", headers=auth_headers, json={"name": "食料品"}
        )
        assert r.status_code == 200, r.text
        assert r.json()["name"] == "食料品"

    async def test_deletes_a_category(
        self, client: AsyncClient, categories_url: str, auth_headers: dict,
        category: Category, db: AsyncSession
    ) -> None:
        r = await client.delete(f"{categories_url}/{category.id}", headers=auth_headers)
        assert r.status_code == 204
        await db.commit()
        assert (
            await db.execute(select(Category).where(Category.id == category.id))
        ).scalar_one_or_none() is None

    async def test_returns_404_for_unknown_category(
        self, client: AsyncClient, categories_url: str, auth_headers: dict
    ) -> None:
        r = await client.put(
            f"{categories_url}/nope", headers=auth_headers, json={"name": "x"}
        )
        assert r.status_code == 404

    async def test_reorder_sets_sort_order(
        self, client: AsyncClient, categories_url: str, auth_headers: dict, category: Category
    ) -> None:
        second = (
            await client.post(categories_url, headers=auth_headers, json={"name": "日用品"})
        ).json()

        r = await client.patch(
            f"{categories_url}/reorder",
            headers=auth_headers,
            json={"ordered_ids": [second["id"], category.id]},
        )
        assert r.status_code == 204, r.text

        listed = (await client.get(categories_url, headers=auth_headers)).json()
        assert [c["name"] for c in listed] == ["日用品", "食費"]

    async def test_categories_are_scoped_to_the_account(
        self, client: AsyncClient, auth_headers: dict, db: AsyncSession,
        account: Account, user
    ) -> None:
        from app.models import AccountUser

        second = Account(name="第2口座", initial_balance=0)
        db.add(second)
        await db.flush()
        db.add(AccountUser(account_id=second.id, user_id=user.id, role="owner"))
        db.add(Category(account_id=second.id, name="別口座のカテゴリ"))
        await db.commit()

        r = await client.get(f"/api/accounts/{account.id}/categories", headers=auth_headers)
        assert "別口座のカテゴリ" not in [c["name"] for c in r.json()]


class TestPaymentMethodCrud:
    async def test_creates_a_credit_card_with_settlement_settings(
        self, client: AsyncClient, methods_url: str, auth_headers: dict
    ) -> None:
        r = await client.post(
            methods_url,
            headers=auth_headers,
            json={
                "name": "新しいカード",
                "type": "credit_card",
                "closing_day": 20,
                "settlement_day": 27,
                "settlement_offset_months": 1,
                "adjust_for_holiday": True,
            },
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["closing_day"] == 20
        assert body["adjust_for_holiday"] is True

    async def test_lists_payment_methods(
        self, client: AsyncClient, methods_url: str, auth_headers: dict,
        credit_card: PaymentMethod, cash: PaymentMethod
    ) -> None:
        r = await client.get(methods_url, headers=auth_headers)
        assert r.status_code == 200
        assert {m["name"] for m in r.json()} == {"テストカード", "現金"}

    async def test_updates_a_payment_method(
        self, client: AsyncClient, methods_url: str, auth_headers: dict,
        credit_card: PaymentMethod
    ) -> None:
        r = await client.put(
            f"{methods_url}/{credit_card.id}",
            headers=auth_headers,
            json={"settlement_day": 27},
        )
        assert r.status_code == 200, r.text
        assert r.json()["settlement_day"] == 27

    async def test_updated_settings_change_new_settlement_dates(
        self, client: AsyncClient, methods_url: str, auth_headers: dict,
        account: Account, credit_card: PaymentMethod, category: Category
    ) -> None:
        """支払い方法の設定変更が、以後の取引の引き落とし月算出に反映されること"""
        await client.put(
            f"{methods_url}/{credit_card.id}",
            headers=auth_headers,
            json={"closing_day": 31, "settlement_offset_months": 1},
        )
        r = await client.post(
            f"/api/accounts/{account.id}/transactions",
            headers=auth_headers,
            json={
                "type": "expense",
                "amount": 1_000,
                "category_id": category.id,
                "transaction_date": "2026-03-20",
                "payment_method_id": credit_card.id,
            },
        )
        # 31日締めなので 3/20 はまだ当月締め → 翌月(4月)引き落とし
        assert r.json()["settlement_year_month"] == "2026-04"

    async def test_deletes_a_payment_method(
        self, client: AsyncClient, methods_url: str, auth_headers: dict,
        cash: PaymentMethod, db: AsyncSession
    ) -> None:
        r = await client.delete(f"{methods_url}/{cash.id}", headers=auth_headers)
        assert r.status_code == 204
        await db.commit()
        assert (
            await db.execute(select(PaymentMethod).where(PaymentMethod.id == cash.id))
        ).scalar_one_or_none() is None

    async def test_returns_404_for_unknown_method(
        self, client: AsyncClient, methods_url: str, auth_headers: dict
    ) -> None:
        assert (
            await client.delete(f"{methods_url}/nope", headers=auth_headers)
        ).status_code == 404


class TestMasterDataScopes:
    async def test_settings_read_scope_cannot_create(
        self, client: AsyncClient, categories_url: str, make_api_key
    ) -> None:
        raw = await make_api_key("settings:read")
        r = await client.post(
            categories_url,
            headers={"Authorization": f"Bearer {raw}"},
            json={"name": "だめなカテゴリ"},
        )
        assert r.status_code == 403

    async def test_settings_write_scope_cannot_delete(
        self, client: AsyncClient, categories_url: str, make_api_key, category: Category
    ) -> None:
        raw = await make_api_key("settings:write")
        r = await client.delete(
            f"{categories_url}/{category.id}", headers={"Authorization": f"Bearer {raw}"}
        )
        assert r.status_code == 403

    async def test_settings_delete_scope_can_delete(
        self, client: AsyncClient, categories_url: str, make_api_key, category: Category
    ) -> None:
        raw = await make_api_key("settings:delete")
        r = await client.delete(
            f"{categories_url}/{category.id}", headers={"Authorization": f"Bearer {raw}"}
        )
        assert r.status_code == 204, r.text
