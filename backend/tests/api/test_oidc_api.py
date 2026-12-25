"""SSO（OpenID Connect）でのログインの結合テスト

SSO のサーバーには接続せず、OidcProvider を偽物に差し替える（サーバーとのやり取りは tests/unit/test_oidc_provider.py で確かめる）。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RefreshToken, User
from app.services.oidc_provider import (
    OidcRejectedError,
    OidcUnavailableError,
    Transaction,
    get_oidc_provider,
)
from tests.conftest import TEST_PASSWORD


class FakeProvider:
    """SSO のサーバーの代わり。codes に、認可コードとユーザー名の組を入れる。"""

    label = "テストの SSO"

    def __init__(self) -> None:
        self.codes: dict[str, str] = {}
        self.down = False
        self.started: list[Transaction] = []

    async def authorization_url(self, tx: Transaction) -> str:
        if self.down:
            raise OidcUnavailableError("down")
        self.started.append(tx)
        return f"https://sso.example/authorize?state={tx.state}"

    async def fetch_username(self, code: str, tx: Transaction) -> str:
        if self.down:
            raise OidcUnavailableError("down")
        # 預けた値が、始めたときのまま戻ってきているか
        assert tx in self.started
        if code not in self.codes:
            raise OidcRejectedError("認可コードが無効です")
        return self.codes.pop(code)


@pytest.fixture
def sso(client: AsyncClient) -> FakeProvider:
    """get_oidc_provider を偽物に差し替える（後始末は client フィクスチャが overrides を消す）"""
    from app.main import app

    fake = FakeProvider()
    app.dependency_overrides[get_oidc_provider] = lambda: fake
    return fake


@pytest.fixture
def sso_disabled(client: AsyncClient) -> None:
    from app.main import app

    app.dependency_overrides[get_oidc_provider] = lambda: None


async def _add_ldap_user(db: AsyncSession, name: str, is_admin: bool = False) -> User:
    u = User(username=name, hashed_password="", is_admin=is_admin, auth="ldap")
    db.add(u)
    await db.commit()
    return u


async def _start(client: AsyncClient, sso: FakeProvider) -> dict[str, str]:
    r = await client.post("/api/auth/oidc/start")
    assert r.status_code == 200, r.text
    assert r.json()["authorization_url"].startswith("https://sso.example/authorize")
    return {"state": sso.started[-1].state, "transaction": r.json()["transaction"]}


async def _login(client: AsyncClient, sso: FakeProvider, username: str) -> Response:
    """SSO で username としてログインし、戻ってきたところまで"""
    tx = await _start(client, sso)
    sso.codes["code-1"] = username
    return await client.post("/api/auth/oidc/callback", json={"code": "code-1", **tx})


async def _token_count(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(RefreshToken)) or 0


class TestConfig:
    async def test_tells_login_screen_whether_sso_is_enabled(
        self, client: AsyncClient, sso: FakeProvider
    ) -> None:
        r = await client.get("/api/auth/config")
        assert (r.status_code, r.json()) == (200, {"oidc_label": "テストの SSO"})

    async def test_disabled(self, client: AsyncClient, sso_disabled: None) -> None:
        r = await client.get("/api/auth/config")
        assert (r.status_code, r.json()) == (200, {"oidc_label": None})
        assert (await client.post("/api/auth/oidc/start")).status_code == 400
        r = await client.post(
            "/api/auth/oidc/callback", json={"code": "c", "state": "s", "transaction": "t"}
        )
        assert r.status_code == 400


class TestLogin:
    async def test_allowed_user_gets_working_tokens(
        self, client: AsyncClient, db: AsyncSession, sso: FakeProvider
    ) -> None:
        hana = await _add_ldap_user(db, "hana", is_admin=True)
        r = await _login(client, sso, "hana")
        assert r.status_code == 200, r.text
        tokens = r.json()
        me = await client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
        )
        # 同じ id のまま、権限もこのアプリの DB の通り
        assert me.json()["id"] == hana.id
        assert me.json()["is_admin"] is True
        r = await client.post(
            "/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        )
        assert r.status_code == 200

    async def test_username_case_is_ignored(
        self, client: AsyncClient, db: AsyncSession, sso: FakeProvider
    ) -> None:
        await _add_ldap_user(db, "Taro")
        assert (await _login(client, sso, "taro")).status_code == 200

    async def test_unknown_user_is_403_and_not_created(
        self, client: AsyncClient, db: AsyncSession, user: User, sso: FakeProvider
    ) -> None:
        r = await _login(client, sso, "stranger")
        assert r.status_code == 403
        assert "stranger" in r.json()["detail"]
        assert await db.scalar(select(func.count()).select_from(User)) == 1
        assert await _token_count(db) == 0

    async def test_same_name_local_user_is_403(
        self, client: AsyncClient, db: AsyncSession, user: User, sso: FakeProvider
    ) -> None:
        # SSO 側に同じ名前の人がいても、ローカルの管理者にはなれない
        assert (await _login(client, sso, user.username)).status_code == 403
        assert await _token_count(db) == 0

    async def test_password_login_still_works(
        self, client: AsyncClient, user: User, sso: FakeProvider
    ) -> None:
        r = await client.post(
            "/api/auth/login", json={"username": user.username, "password": TEST_PASSWORD}
        )
        assert r.status_code == 200


class TestRejected:
    async def test_code_cannot_be_used_twice(
        self, client: AsyncClient, db: AsyncSession, sso: FakeProvider
    ) -> None:
        await _add_ldap_user(db, "hana")
        tx = await _start(client, sso)
        sso.codes["code-1"] = "hana"
        body = {"code": "code-1", **tx}
        assert (await client.post("/api/auth/oidc/callback", json=body)).status_code == 200
        assert (await client.post("/api/auth/oidc/callback", json=body)).status_code == 400

    async def test_state_and_transaction_must_match(
        self, client: AsyncClient, db: AsyncSession, sso: FakeProvider
    ) -> None:
        await _add_ldap_user(db, "hana")
        first, second = await _start(client, sso), await _start(client, sso)
        sso.codes["code-1"] = "hana"
        for bad in (
            {**first, "state": second["state"]},
            {**first, "transaction": "broken"},
        ):
            r = await client.post("/api/auth/oidc/callback", json={"code": "code-1", **bad})
            assert r.status_code == 400
        # 断ったときは、SSO のサーバーに認可コードを送っていない
        assert "code-1" in sso.codes
        assert await _token_count(db) == 0

    async def test_transaction_is_not_an_access_token(
        self, client: AsyncClient, sso: FakeProvider
    ) -> None:
        tx = await _start(client, sso)
        r = await client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {tx['transaction']}"}
        )
        assert r.status_code == 401

    async def test_server_down_is_503(
        self, client: AsyncClient, sso: FakeProvider
    ) -> None:
        tx = await _start(client, sso)
        sso.down = True
        assert (await client.post("/api/auth/oidc/start")).status_code == 503
        r = await client.post("/api/auth/oidc/callback", json={"code": "c", **tx})
        assert r.status_code == 503
        assert "パスワード" in r.json()["detail"]
