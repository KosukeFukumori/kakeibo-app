"""LDAP ログインと、ログインを許可する LDAP ユーザーの管理の結合テスト

LDAP サーバーには接続せず、Directory を偽物に差し替える（FastAPI の依存関数 get_directory を dependency_overrides で置き換える）。
"""

from __future__ import annotations

from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import create_access_token
from app.models import (
    Account,
    PaymentMethod,
    RecurringTransaction,
    RefreshToken,
    Transaction,
    User,
)
from app.services.ldap_directory import (
    DirectoryError,
    DirectoryUser,
    get_directory,
)
from tests.conftest import TEST_PASSWORD

NAS_PASSWORD = "nas-password"


class FakeDirectory:
    """LDAP サーバーの代わり。名前は小文字で持つ。"""

    server_label = "ldaps://nas.example"

    def __init__(self) -> None:
        self.users: dict[str, tuple[str, str]] = {}
        self.down = False
        self.checked: list[str] = []

    def add(self, name: str, password: str = NAS_PASSWORD, display: str = "") -> None:
        self.users[name] = (password, display or name)

    def list_users(self) -> list[DirectoryUser]:
        if self.down:
            raise DirectoryError("LDAP サーバーにつながりません: down")
        return [
            DirectoryUser(name=n, display_name=d)
            for n, (_, d) in sorted(self.users.items())
        ]

    def check_password(self, name: str, password: str) -> bool:
        if self.down:
            raise DirectoryError("LDAP サーバーにつながりません: down")
        self.checked.append(name)
        entry = self.users.get(name)
        return bool(password) and entry is not None and entry[0] == password


@pytest.fixture
def directory(client: AsyncClient) -> FakeDirectory:
    """get_directory を偽物に差し替える（後始末は client フィクスチャが overrides を消す）"""
    from app.main import app

    fake = FakeDirectory()
    app.dependency_overrides[get_directory] = lambda: fake
    return fake


@pytest.fixture
def ldap_disabled(client: AsyncClient) -> None:
    from app.main import app

    app.dependency_overrides[get_directory] = lambda: None


def _headers(u: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(u.id)}"}


async def _put(client: AsyncClient, headers: dict, *names: str):  # noqa: ANN202
    return await client.put("/api/users/ldap", json={"names": list(names)}, headers=headers)


async def _login(client: AsyncClient, name: str, password: str = NAS_PASSWORD):  # noqa: ANN202
    return await client.post(
        "/api/auth/login", json={"username": name, "password": password}
    )


async def _get_user(db: AsyncSession, name: str) -> User | None:
    # 他のフィクスチャの属性を期限切れにしないよう、取得した行だけ最新にする
    return (
        await db.execute(
            select(User)
            .where(User.username == name)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()


class TestLdapLogin:
    async def test_logs_in_with_nas_password(
        self, client: AsyncClient, db: AsyncSession, user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        directory.add("hana", display="花子")
        assert (await _put(client, auth_headers, "hana")).status_code == 200

        r = await _login(client, "hana")
        assert r.status_code == 200, r.text
        tokens = r.json()
        assert tokens["access_token"] and tokens["refresh_token"]
        me = await client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        assert me.json()["auth"] == "ldap"
        assert me.json()["is_admin"] is False
        # リフレッシュトークンも従来どおり使える
        r2 = await client.post(
            "/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        )
        assert r2.status_code == 200

    async def test_wrong_password_is_401(
        self, client: AsyncClient, user: User, auth_headers: dict,
        directory: FakeDirectory,
    ) -> None:
        directory.add("hana")
        await _put(client, auth_headers, "hana")
        assert (await _login(client, "hana", "nope")).status_code == 401
        # 空のパスワードも通さない
        assert (await _login(client, "hana", "")).status_code == 401

    async def test_unallowed_nas_user_is_401_without_asking_ldap(
        self, client: AsyncClient, user: User, directory: FakeDirectory
    ) -> None:
        directory.add("jiro")
        assert (await _login(client, "jiro")).status_code == 401
        assert directory.checked == []

    async def test_ldap_down_is_503(
        self, client: AsyncClient, user: User, auth_headers: dict,
        directory: FakeDirectory,
    ) -> None:
        directory.add("hana")
        await _put(client, auth_headers, "hana")
        directory.down = True
        r = await _login(client, "hana")
        assert r.status_code == 503
        assert "LDAP サーバーにつながりません" in r.json()["detail"]
        # 復旧すればそのまま入れる
        directory.down = False
        assert (await _login(client, "hana")).status_code == 200

    async def test_ldap_user_with_ldap_disabled_is_503(
        self, client: AsyncClient, db: AsyncSession, user: User,
        ldap_disabled: None,
    ) -> None:
        db.add(User(username="hana", hashed_password="", auth="ldap"))
        await db.commit()
        r = await _login(client, "hana")
        assert r.status_code == 503

    async def test_uppercase_input_finds_lowercase_ldap_user(
        self, client: AsyncClient, user: User, auth_headers: dict,
        directory: FakeDirectory,
    ) -> None:
        directory.add("hana")
        await _put(client, auth_headers, "hana")
        r = await _login(client, "Hana")
        assert r.status_code == 200, r.text
        assert directory.checked == ["hana"]

    async def test_local_user_login_is_unchanged(
        self, client: AsyncClient, user: User, directory: FakeDirectory
    ) -> None:
        assert (await _login(client, "tester", TEST_PASSWORD)).status_code == 200
        assert directory.checked == []

    async def test_ldap_user_cannot_change_password(
        self, client: AsyncClient, db: AsyncSession, user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        directory.add("hana")
        await _put(client, auth_headers, "hana")
        hana = await _get_user(db, "hana")
        assert hana is not None
        r = await client.put(
            "/api/auth/me/password",
            json={"current_password": NAS_PASSWORD, "new_password": "new-password"},
            headers=_headers(hana),
        )
        assert r.status_code == 400
        assert "NAS" in r.json()["detail"]


class TestLdapListing:
    async def test_lists_server_users_with_allowed_and_local_exists(
        self, client: AsyncClient, user: User, other_user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        directory.add("hana", display="花子")
        directory.add("outsider")
        directory.add("jiro")
        await _put(client, auth_headers, "hana")
        r = await client.get("/api/users/ldap", headers=auth_headers)
        assert r.status_code == 200
        body = r.json()
        assert body["enabled"] is True
        assert body["server"] == "ldaps://nas.example"
        assert body["error"] is None
        assert body["users"] == [
            {"name": "hana", "display_name": "花子", "allowed": True, "local_exists": False},
            {"name": "jiro", "display_name": "jiro", "allowed": False, "local_exists": False},
            {"name": "outsider", "display_name": "outsider", "allowed": False, "local_exists": True},
        ]

    async def test_disabled(
        self, client: AsyncClient, user: User, auth_headers: dict,
        ldap_disabled: None,
    ) -> None:
        r = await client.get("/api/users/ldap", headers=auth_headers)
        assert r.status_code == 200
        assert r.json() == {"enabled": False, "server": None, "users": [], "error": None}

    async def test_when_down_shows_only_allowed_with_error(
        self, client: AsyncClient, user: User, auth_headers: dict,
        directory: FakeDirectory,
    ) -> None:
        directory.add("hana", display="花子")
        directory.add("jiro")
        await _put(client, auth_headers, "hana")
        directory.down = True
        r = await client.get("/api/users/ldap", headers=auth_headers)
        assert r.status_code == 200
        body = r.json()
        assert "つながりません" in body["error"]
        assert [(u["name"], u["allowed"]) for u in body["users"]] == [("hana", True)]
        # つながらない間は新しく許可できないが、外すことはできる
        assert (await _put(client, auth_headers, "hana", "jiro")).status_code == 503
        assert (await _put(client, auth_headers, "hana")).status_code == 200
        assert (await _put(client, auth_headers)).status_code == 200

    async def test_user_removed_from_ldap_stays_listed_until_unallowed(
        self, client: AsyncClient, user: User, auth_headers: dict,
        directory: FakeDirectory,
    ) -> None:
        directory.add("hana")
        await _put(client, auth_headers, "hana")
        del directory.users["hana"]
        body = (await client.get("/api/users/ldap", headers=auth_headers)).json()
        assert [(u["name"], u["allowed"]) for u in body["users"]] == [("hana", True)]
        assert (await _put(client, auth_headers)).status_code == 200

    async def test_non_admin_is_403(
        self, client: AsyncClient, other_user: User, other_auth_headers: dict,
        directory: FakeDirectory,
    ) -> None:
        r = await client.get("/api/users/ldap", headers=other_auth_headers)
        assert r.status_code == 403
        r = await _put(client, other_auth_headers, "hana")
        assert r.status_code == 403

    async def test_users_list_includes_auth(
        self, client: AsyncClient, user: User, auth_headers: dict,
        directory: FakeDirectory,
    ) -> None:
        directory.add("hana")
        await _put(client, auth_headers, "hana")
        r = await client.get("/api/users", headers=auth_headers)
        assert {u["username"]: u["auth"] for u in r.json()} == {
            "tester": "local",
            "hana": "ldap",
        }


class TestSetLdapUsers:
    async def test_adds_as_regular_ldap_user_and_removes(
        self, client: AsyncClient, db: AsyncSession, user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        directory.add("hana")
        directory.add("jiro")
        r = await _put(client, auth_headers, "hana", "jiro")
        assert r.status_code == 200, r.text
        assert {u["name"] for u in r.json()["users"] if u["allowed"]} == {"hana", "jiro"}
        hana = await _get_user(db, "hana")
        assert hana is not None
        assert (hana.is_admin, hana.auth, hana.hashed_password) == (False, "ldap", "")

        r = await _put(client, auth_headers, "hana")
        assert r.status_code == 200
        assert await _get_user(db, "jiro") is None
        assert await _get_user(db, "hana") is not None

    async def test_unknown_name_is_400(
        self, client: AsyncClient, db: AsyncSession, user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        r = await _put(client, auth_headers, "ghost")
        assert r.status_code == 400
        assert "LDAP サーバーにいない" in r.json()["detail"]
        assert await _get_user(db, "ghost") is None

    async def test_disabled_is_400(
        self, client: AsyncClient, user: User, auth_headers: dict,
        ldap_disabled: None,
    ) -> None:
        assert (await _put(client, auth_headers, "hana")).status_code == 400

    async def test_switches_local_user_keeping_id_and_data(
        self, client: AsyncClient, db: AsyncSession, user: User, other_user: User,
        account: Account, cash: PaymentMethod, auth_headers: dict,
        directory: FakeDirectory,
    ) -> None:
        directory.add("outsider")
        login = await client.post(
            "/api/auth/login", json={"username": "outsider", "password": TEST_PASSWORD}
        )
        refresh = login.json()["refresh_token"]
        old_id = other_user.id
        db.add(
            Transaction(
                user_id=old_id, account_id=account.id, type="expense", amount=100,
                transaction_date=date(2026, 1, 1), payment_method_id=cash.id,
            )
        )
        await db.commit()

        r = await _put(client, auth_headers, "outsider")
        assert r.status_code == 200, r.text

        switched = await _get_user(db, "outsider")
        assert switched is not None
        assert switched.id == old_id
        assert (switched.auth, switched.hashed_password) == ("ldap", "")
        tx = (await db.execute(select(Transaction).where(Transaction.user_id == old_id))).scalars().all()
        assert len(tx) == 1
        # 有効だったリフレッシュトークンは失効する
        r = await client.post("/api/auth/refresh", json={"refresh_token": refresh})
        assert r.status_code == 401
        # 以降は NAS のパスワードでだけログインできる
        assert (await _login(client, "outsider", TEST_PASSWORD)).status_code == 401
        assert (await _login(client, "outsider")).status_code == 200

    async def test_unallow_user_with_transaction_is_409(
        self, client: AsyncClient, db: AsyncSession, user: User, account: Account,
        cash: PaymentMethod, auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        directory.add("hana")
        await _put(client, auth_headers, "hana")
        hana = await _get_user(db, "hana")
        assert hana is not None
        db.add(
            Transaction(
                user_id=hana.id, account_id=account.id, type="expense", amount=100,
                transaction_date=date(2026, 1, 1), payment_method_id=cash.id,
            )
        )
        await db.commit()
        r = await _put(client, auth_headers)
        assert r.status_code == 409
        assert "取引を登録している" in r.json()["detail"]
        assert await _get_user(db, "hana") is not None

    async def test_unallow_removes_refresh_tokens(
        self, client: AsyncClient, db: AsyncSession, user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        directory.add("hana")
        await _put(client, auth_headers, "hana")
        assert (await _login(client, "hana")).status_code == 200
        r = await _put(client, auth_headers)
        assert r.status_code == 200, r.text
        assert (await db.execute(select(RefreshToken).where(RefreshToken.user_id != user.id))).first() is None

    async def test_cannot_unallow_self(
        self, client: AsyncClient, db: AsyncSession, user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        directory.add("hana")
        await _put(client, auth_headers, "hana")
        await client.patch(
            f"/api/users/{(await _get_user(db, 'hana')).id}",  # type: ignore[union-attr]
            json={"is_admin": True}, headers=auth_headers,
        )
        hana = await _get_user(db, "hana")
        assert hana is not None
        r = await _put(client, _headers(hana))
        assert r.status_code == 400
        assert "自分自身" in r.json()["detail"]
        assert await _get_user(db, "hana") is not None

    async def test_unallow_is_atomic_when_one_user_cannot_be_removed(
        self, client: AsyncClient, db: AsyncSession, user: User, account: Account,
        cash: PaymentMethod, auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        directory.add("hana")
        directory.add("jiro")
        await _put(client, auth_headers, "hana", "jiro")
        hana = await _get_user(db, "hana")
        assert hana is not None
        db.add(
            Transaction(
                user_id=hana.id, account_id=account.id, type="expense", amount=1,
                transaction_date=date(2026, 1, 1), payment_method_id=cash.id,
            )
        )
        await db.commit()
        assert (await _put(client, auth_headers)).status_code == 409
        # jiro だけ消えるようなことはない
        assert await _get_user(db, "jiro") is not None


class TestLastLocalAdmin:
    async def _ldap_admin(
        self, client: AsyncClient, db: AsyncSession, headers: dict,
        directory: FakeDirectory,
    ) -> User:
        directory.add("hana")
        await _put(client, headers, "hana")
        hana = await _get_user(db, "hana")
        assert hana is not None
        r = await client.patch(
            f"/api/users/{hana.id}", json={"is_admin": True}, headers=headers
        )
        assert r.status_code == 200
        assert r.json()["auth"] == "ldap"
        return hana

    async def test_cannot_demote_or_delete_last_local_admin(
        self, client: AsyncClient, db: AsyncSession, user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        hana = await self._ldap_admin(client, db, auth_headers, directory)
        hana_headers = _headers(hana)
        r = await client.patch(
            f"/api/users/{user.id}", json={"is_admin": False}, headers=hana_headers
        )
        assert r.status_code == 400
        r = await client.delete(f"/api/users/{user.id}", headers=hana_headers)
        assert r.status_code == 400
        # LDAP の管理者は降格できる
        r = await client.patch(
            f"/api/users/{hana.id}", json={"is_admin": False}, headers=auth_headers
        )
        assert r.status_code == 200

    async def test_can_demote_when_another_local_admin_exists(
        self, client: AsyncClient, db: AsyncSession, user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        hana = await self._ldap_admin(client, db, auth_headers, directory)
        db.add(User(username="second", hashed_password="x", is_admin=True))
        await db.commit()
        r = await client.patch(
            f"/api/users/{user.id}", json={"is_admin": False}, headers=_headers(hana)
        )
        assert r.status_code == 200

    async def test_cannot_switch_last_local_admin_to_ldap(
        self, client: AsyncClient, db: AsyncSession, user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        hana = await self._ldap_admin(client, db, auth_headers, directory)
        directory.add("tester")
        r = await _put(client, _headers(hana), "hana", "tester")
        assert r.status_code == 400
        tester = await _get_user(db, "tester")
        assert tester is not None and tester.auth == "local"

    async def test_can_switch_local_non_admin(
        self, client: AsyncClient, db: AsyncSession, user: User, other_user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        directory.add("outsider")
        assert (await _put(client, auth_headers, "outsider")).status_code == 200


class TestUserDeletion:
    """既存の DELETE /api/users/{user_id}（LDAP 導入前は取引を持つユーザーの削除が 500 だった）"""

    async def test_user_with_transaction_is_409(
        self, client: AsyncClient, db: AsyncSession, user: User, other_user: User,
        account: Account, cash: PaymentMethod, auth_headers: dict,
    ) -> None:
        db.add(
            Transaction(
                user_id=other_user.id, account_id=account.id, type="expense",
                amount=100, transaction_date=date(2026, 1, 1),
                payment_method_id=cash.id,
            )
        )
        await db.commit()
        r = await client.delete(f"/api/users/{other_user.id}", headers=auth_headers)
        assert r.status_code == 409
        assert "取引を登録している" in r.json()["detail"]

    async def test_user_with_recurring_transaction_is_409(
        self, client: AsyncClient, db: AsyncSession, user: User, other_user: User,
        account: Account, cash: PaymentMethod, auth_headers: dict,
    ) -> None:
        db.add(
            RecurringTransaction(
                user_id=other_user.id, account_id=account.id, type="expense",
                amount=100, payment_method_id=cash.id, day_of_month=1,
            )
        )
        await db.commit()
        r = await client.delete(f"/api/users/{other_user.id}", headers=auth_headers)
        assert r.status_code == 409

    async def test_user_with_refresh_token_can_be_deleted(
        self, client: AsyncClient, db: AsyncSession, user: User, other_user: User,
        auth_headers: dict,
    ) -> None:
        r = await _login(client, "outsider", TEST_PASSWORD)
        assert r.status_code == 200
        r = await client.delete(f"/api/users/{other_user.id}", headers=auth_headers)
        assert r.status_code == 204
        assert await _get_user(db, "outsider") is None
        left = (await db.execute(select(RefreshToken))).scalars().all()
        assert left == []


async def test_ldap_route_is_not_taken_as_user_id(
    client: AsyncClient, user: User, auth_headers: dict, directory: FakeDirectory
) -> None:
    assert (await client.get("/api/users/ldap", headers=auth_headers)).status_code == 200




class TestCaseInsensitiveNames:
    async def test_switches_user_with_uppercase_name_keeping_username(
        self, client: AsyncClient, db: AsyncSession, user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        taro = User(username="Taro", hashed_password="x", is_admin=False)
        db.add(taro)
        await db.commit()
        old_id = taro.id
        directory.add("taro")

        listed = (await client.get("/api/users/ldap", headers=auth_headers)).json()
        assert [(u["name"], u["local_exists"], u["allowed"]) for u in listed["users"]] == [
            ("taro", True, False)
        ]

        r = await _put(client, auth_headers, "Taro")
        assert r.status_code == 200, r.text
        users = (
            await db.execute(
                select(User)
                .where(func.lower(User.username) == "taro")
                .execution_options(populate_existing=True)
            )
        ).scalars().all()
        assert len(users) == 1
        assert (users[0].id, users[0].username, users[0].auth) == (old_id, "Taro", "ldap")
        assert [(u["name"], u["allowed"]) for u in r.json()["users"]] == [("taro", True)]

        # 大文字・小文字どちらの入力でも入れ、LDAP には小文字で問い合わせる
        for typed in ("Taro", "taro", "TARO"):
            assert (await _login(client, typed)).status_code == 200, typed
        assert set(directory.checked) == {"taro"}

        # 解除も小文字同士で比べる
        assert (await _put(client, auth_headers)).status_code == 200
        assert (await db.execute(select(User).where(func.lower(User.username) == "taro"))).first() is None

    async def test_ambiguous_local_names_are_400(
        self, client: AsyncClient, db: AsyncSession, user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        db.add_all([
            User(username="Taro", hashed_password="x"),
            User(username="TARO", hashed_password="x"),
        ])
        await db.commit()
        directory.add("taro")
        r = await _put(client, auth_headers, "taro")
        assert r.status_code == 400
        auths = (await db.execute(select(User.auth).where(User.username != "tester"))).scalars().all()
        assert auths == ["local", "local"]


class TestRevertToLocal:
    async def _ldap_user_with_data(
        self, client: AsyncClient, db: AsyncSession, headers: dict,
        directory: FakeDirectory, account: Account, cash: PaymentMethod,
    ) -> User:
        directory.add("hana")
        await _put(client, headers, "hana")
        hana = await _get_user(db, "hana")
        assert hana is not None
        db.add(
            Transaction(
                user_id=hana.id, account_id=account.id, type="expense", amount=100,
                transaction_date=date(2026, 1, 1), payment_method_id=cash.id,
            )
        )
        await db.commit()
        return hana

    async def test_reverts_keeping_id_data_and_revokes_tokens(
        self, client: AsyncClient, db: AsyncSession, user: User, account: Account,
        cash: PaymentMethod, auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        hana = await self._ldap_user_with_data(
            client, db, auth_headers, directory, account, cash
        )
        refresh = (await _login(client, "hana")).json()["refresh_token"]
        checked_before = list(directory.checked)

        r = await client.put(
            f"/api/users/{hana.id}/local-password",
            json={"password": "new-password"}, headers=auth_headers,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert (body["id"], body["username"], body["is_admin"], body["auth"]) == (
            hana.id, "hana", False, "local"
        )
        assert (await db.execute(select(Transaction).where(Transaction.user_id == hana.id))).scalars().all()
        assert (await client.post("/api/auth/refresh", json={"refresh_token": refresh})).status_code == 401
        assert (await _login(client, "hana", "new-password")).status_code == 200
        # NAS のパスワードではもう入れず、LDAP にも問い合わせない
        assert (await _login(client, "hana", NAS_PASSWORD)).status_code == 401
        assert directory.checked == checked_before

        # 一覧では「同名のローカルユーザーがいる・未許可」になり、再び切り替えられる
        listed = (await client.get("/api/users/ldap", headers=auth_headers)).json()
        assert [(u["name"], u["allowed"], u["local_exists"]) for u in listed["users"]] == [
            ("hana", False, True)
        ]
        assert (await _put(client, auth_headers, "hana")).status_code == 200
        again = await _get_user(db, "hana")
        assert again is not None and (again.id, again.auth) == (hana.id, "ldap")

    async def test_local_user_is_400_and_missing_is_404_and_short_is_422(
        self, client: AsyncClient, user: User, other_user: User,
        auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        r = await client.put(
            f"/api/users/{other_user.id}/local-password",
            json={"password": "new-password"}, headers=auth_headers,
        )
        assert r.status_code == 400
        r = await client.put(
            "/api/users/none/local-password",
            json={"password": "new-password"}, headers=auth_headers,
        )
        assert r.status_code == 404
        r = await client.put(
            f"/api/users/{other_user.id}/local-password",
            json={"password": "short"}, headers=auth_headers,
        )
        assert r.status_code == 422

    async def test_non_admin_is_403(
        self, client: AsyncClient, user: User, other_user: User,
        other_auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        r = await client.put(
            f"/api/users/{user.id}/local-password",
            json={"password": "new-password"}, headers=other_auth_headers,
        )
        assert r.status_code == 403

    async def test_works_when_ldap_disabled_and_for_self(
        self, client: AsyncClient, db: AsyncSession, user: User,
        ldap_disabled: None,
    ) -> None:
        hana = User(username="hana", hashed_password="", auth="ldap", is_admin=True)
        db.add(hana)
        await db.commit()
        r = await client.put(
            f"/api/users/{hana.id}/local-password",
            json={"password": "new-password"}, headers=_headers(hana),
        )
        assert r.status_code == 200, r.text
        assert (await _login(client, "hana", "new-password")).status_code == 200

    async def test_unallow_409_mentions_revert(
        self, client: AsyncClient, db: AsyncSession, user: User, account: Account,
        cash: PaymentMethod, auth_headers: dict, directory: FakeDirectory,
    ) -> None:
        await self._ldap_user_with_data(client, db, auth_headers, directory, account, cash)
        r = await _put(client, auth_headers)
        assert r.status_code == 409
        assert "ローカルのユーザーに戻すことはできます" in r.json()["detail"]
