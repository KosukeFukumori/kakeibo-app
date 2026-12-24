"""月次登録リマインダーの表示判定の結合テスト"""

from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import create_access_token
from app.models import (Account, AccountUser, RecurringTransaction,
                        Transaction, User)

MONTH = "2026-11"


@pytest.fixture
def status_url(account: Account) -> str:
    return f"/api/accounts/{account.id}/recurring-reminder/status"


@pytest.fixture
async def template(db: AsyncSession, user: User, account: Account) -> RecurringTransaction:
    """毎月25日・翌月計上の定期取引（2026-11 に月次登録すると取引日は 2026-12-25）"""
    tmpl = RecurringTransaction(
        user_id=user.id,
        account_id=account.id,
        type="expense",
        amount=1000,
        description="サブスク",
        day_of_month=25,
        offset_months=1,
    )
    db.add(tmpl)
    await db.commit()
    return tmpl


@pytest.fixture
async def partner(db: AsyncSession, account: Account) -> User:
    """同じ口座を共有する別ユーザー"""
    from tests.conftest import _test_password_hash

    u = User(username="partner", hashed_password=_test_password_hash(), is_admin=False)
    db.add(u)
    await db.flush()
    db.add(AccountUser(account_id=account.id, user_id=u.id, role="member"))
    await db.commit()
    return u


async def _add_generated(
    db: AsyncSession, user: User, account: Account, tmpl: RecurringTransaction, d: date
) -> None:
    db.add(Transaction(
        user_id=user.id,
        account_id=account.id,
        type="expense",
        amount=1000,
        description="サブスク",
        transaction_date=d,
        is_recurring=True,
        recurring_id=tmpl.id,
        status="confirmed",
    ))
    await db.commit()


class TestReminderStatus:
    async def test_not_suppressed_before_generation(
        self, client: AsyncClient, status_url: str, auth_headers: dict,
        template: RecurringTransaction,
    ) -> None:
        r = await client.get(status_url, headers=auth_headers, params={"month": MONTH})
        assert r.status_code == 200, r.text
        assert r.json() == {"suppressed": False, "reason": None}

    async def test_registered_by_another_user_suppresses_for_everyone(
        self, client: AsyncClient, status_url: str, db: AsyncSession,
        user: User, partner: User, account: Account, template: RecurringTransaction,
    ) -> None:
        # partner が月次登録した取引（offset_months=1 なので翌月の日付）
        await _add_generated(db, partner, account, template, date(2026, 12, 25))

        headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}
        r = await client.get(status_url, headers=headers, params={"month": MONTH})
        assert r.json() == {"suppressed": True, "reason": "registered"}

    async def test_transaction_of_other_month_does_not_count(
        self, client: AsyncClient, status_url: str, auth_headers: dict, db: AsyncSession,
        user: User, account: Account, template: RecurringTransaction,
    ) -> None:
        # 前月分（2026-10 に月次登録 → 2026-11-25）は 2026-11 の登録とはみなさない
        await _add_generated(db, user, account, template, date(2026, 11, 25))

        r = await client.get(status_url, headers=auth_headers, params={"month": MONTH})
        assert r.json() == {"suppressed": False, "reason": None}

    async def test_dismissed_is_per_user(
        self, client: AsyncClient, status_url: str, auth_headers: dict,
        partner: User, account: Account, template: RecurringTransaction,
    ) -> None:
        r = await client.post(
            f"/api/accounts/{account.id}/recurring-reminder/suppress",
            headers=auth_headers, json={"month": MONTH, "reason": "dismissed"},
        )
        assert r.status_code == 200, r.text

        r = await client.get(status_url, headers=auth_headers, params={"month": MONTH})
        assert r.json() == {"suppressed": True, "reason": "dismissed"}

        partner_headers = {"Authorization": f"Bearer {create_access_token(partner.id)}"}
        r = await client.get(status_url, headers=partner_headers, params={"month": MONTH})
        assert r.json() == {"suppressed": False, "reason": None}


class TestSuppressValidation:
    async def test_rejects_unknown_reason_with_422(
        self, client: AsyncClient, account: Account, auth_headers: dict,
    ) -> None:
        """migrations の CHECK 制約に無い reason は 422 で弾く（以前は IntegrityError が 500 になっていた）"""
        r = await client.post(
            f"/api/accounts/{account.id}/recurring-reminder/suppress",
            headers=auth_headers, json={"month": MONTH, "reason": "bogus-value"},
        )
        assert r.status_code == 422, r.text

    async def test_rejects_out_of_range_month_with_422(
        self, client: AsyncClient, account: Account, auth_headers: dict,
    ) -> None:
        r = await client.post(
            f"/api/accounts/{account.id}/recurring-reminder/suppress",
            headers=auth_headers, json={"month": "2026-13", "reason": "dismissed"},
        )
        assert r.status_code == 422, r.text

    async def test_existing_row_is_not_overwritten_and_response_matches_db(
        self, client: AsyncClient, account: Account, auth_headers: dict, status_url: str,
    ) -> None:
        """既存行があるとき、保存されている reason を返す（受け取った値をそのまま返すと DB と食い違う）"""
        url = f"/api/accounts/{account.id}/recurring-reminder/suppress"
        r = await client.post(
            url, headers=auth_headers, json={"month": MONTH, "reason": "dismissed"}
        )
        assert r.json() == {"suppressed": True, "reason": "dismissed"}

        r = await client.post(
            url, headers=auth_headers, json={"month": MONTH, "reason": "registered"}
        )
        assert r.status_code == 200, r.text
        assert r.json() == {"suppressed": True, "reason": "dismissed"}

        r = await client.get(status_url, headers=auth_headers, params={"month": MONTH})
        assert r.json() == {"suppressed": True, "reason": "dismissed"}
