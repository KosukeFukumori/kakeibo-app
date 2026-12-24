"""/api/auth/* の結合テスト

リフレッシュトークンのローテーションと再利用検知は、盗難トークンの悪用を防ぐための中核的な挙動なので重点的に検証する。
"""

import asyncio

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import hash_token
from app.models import Account, RefreshToken, User
from app.routers import auth as auth_router
from tests.conftest import TEST_PASSWORD


class TestSetup:
    async def test_creates_admin_account_and_defaults(
        self, client: AsyncClient, db: AsyncSession
    ) -> None:
        r = await client.post(
            "/api/auth/setup",
            json={"username": "owner", "password": "initial-pw", "initial_balance": 50_000},
        )
        assert r.status_code == 201, r.text

        created = (await db.execute(select(User).where(User.username == "owner"))).scalar_one()
        assert created.is_admin is True
        account = (await db.execute(select(Account))).scalars().first()
        assert account is not None
        assert account.initial_balance == 50_000

    async def test_is_rejected_once_a_user_exists(
        self, client: AsyncClient, user: User
    ) -> None:
        r = await client.post(
            "/api/auth/setup",
            json={"username": "second", "password": "initial-pw", "initial_balance": 0},
        )
        assert r.status_code == 409

    @pytest.mark.parametrize(
        "payload",
        [
            {"username": "owner", "password": "short", "initial_balance": 0},   # 8文字未満
            {"username": "", "password": "initial-pw", "initial_balance": 0},   # 空ユーザー名
            {"username": "owner", "password": "initial-pw", "initial_balance": -1},  # 負の残高
        ],
    )
    async def test_validates_payload(self, client: AsyncClient, payload: dict) -> None:
        r = await client.post("/api/auth/setup", json=payload)
        assert r.status_code == 422


class TestLogin:
    async def test_returns_tokens_for_valid_credentials(
        self, client: AsyncClient, user: User
    ) -> None:
        r = await client.post(
            "/api/auth/login", json={"username": "tester", "password": TEST_PASSWORD}
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["access_token"] and body["refresh_token"]

    async def test_rejects_wrong_password(self, client: AsyncClient, user: User) -> None:
        r = await client.post(
            "/api/auth/login", json={"username": "tester", "password": "wrong-password"}
        )
        assert r.status_code == 401

    async def test_rejects_unknown_user(self, client: AsyncClient, user: User) -> None:
        r = await client.post(
            "/api/auth/login", json={"username": "nobody", "password": TEST_PASSWORD}
        )
        assert r.status_code == 401

    async def test_stores_refresh_token_only_as_hash(
        self, client: AsyncClient, db: AsyncSession, user: User
    ) -> None:
        r = await client.post(
            "/api/auth/login", json={"username": "tester", "password": TEST_PASSWORD}
        )
        plaintext = r.json()["refresh_token"]
        stored = (await db.execute(select(RefreshToken))).scalars().all()
        assert len(stored) == 1
        assert stored[0].token_hash != plaintext


class TestMe:
    async def test_returns_current_user(
        self, client: AsyncClient, user: User, auth_headers: dict
    ) -> None:
        r = await client.get("/api/auth/me", headers=auth_headers)
        assert r.status_code == 200
        assert r.json()["username"] == "tester"

    async def test_does_not_leak_password_hash(
        self, client: AsyncClient, user: User, auth_headers: dict
    ) -> None:
        r = await client.get("/api/auth/me", headers=auth_headers)
        assert "hashed_password" not in r.json()

    async def test_requires_authentication(self, client: AsyncClient) -> None:
        # HTTPBearer は Authorization ヘッダー自体が無い場合 401 を返す
        assert (await client.get("/api/auth/me")).status_code == 401

    async def test_rejects_invalid_token(self, client: AsyncClient) -> None:
        r = await client.get("/api/auth/me", headers={"Authorization": "Bearer bogus"})
        assert r.status_code == 401

    async def test_rejects_refresh_token_used_as_access_token(
        self, client: AsyncClient, user: User
    ) -> None:
        from app.auth import create_refresh_token

        r = await client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {create_refresh_token(user.id)}"},
        )
        assert r.status_code == 401


class TestRefresh:
    async def _login(self, client: AsyncClient) -> dict:
        r = await client.post(
            "/api/auth/login", json={"username": "tester", "password": TEST_PASSWORD}
        )
        return r.json()

    async def test_issues_a_new_token_pair(self, client: AsyncClient, user: User) -> None:
        tokens = await self._login(client)
        r = await client.post(
            "/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        )
        assert r.status_code == 200, r.text
        assert r.json()["refresh_token"] != tokens["refresh_token"]

    async def test_rotated_token_works(self, client: AsyncClient, user: User) -> None:
        tokens = await self._login(client)
        rotated = (
            await client.post(
                "/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
            )
        ).json()
        r = await client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {rotated['access_token']}"}
        )
        assert r.status_code == 200

    async def _refresh(self, client: AsyncClient, refresh_token: str) -> Response:
        return await client.post("/api/auth/refresh", json={"refresh_token": refresh_token})

    async def test_old_token_is_rejected_once_the_successor_is_used(
        self, client: AsyncClient, user: User
    ) -> None:
        tokens = await self._login(client)
        rotated = (await self._refresh(client, tokens["refresh_token"])).json()
        assert (await self._refresh(client, rotated["refresh_token"])).status_code == 200

        replay = await self._refresh(client, tokens["refresh_token"])
        assert replay.status_code == 401

    async def test_reuse_revokes_the_whole_token_family(
        self,
        client: AsyncClient,
        db: AsyncSession,
        user: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """後継が使われたあとのトークンの再利用を検知したら、有効なトークンも一括で使えなくする"""
        tokens = await self._login(client)
        rotated = (await self._refresh(client, tokens["refresh_token"])).json()
        latest = (await self._refresh(client, rotated["refresh_token"])).json()

        # 猶予を過ぎてから盗まれた古いトークンが再提示された（＝再利用検知）
        monkeypatch.setattr(auth_router, "REFRESH_REUSE_GRACE_SECONDS", -1)
        replay = await self._refresh(client, tokens["refresh_token"])
        assert replay.status_code == 401

        # 正規ユーザーが保持していた最新のトークンも使えなくなる
        after = await self._refresh(client, latest["refresh_token"])
        assert after.status_code == 401
        # 失効済みの分も含めて削除され、古いトークンが再び全失効を起こす余地を残さない
        assert (await db.execute(select(RefreshToken))).first() is None

    async def test_reuse_within_grace_does_not_revoke_the_family(
        self, client: AsyncClient, user: User
    ) -> None:
        """失効の直後に届いた再利用はタブ間の競合とみなし、そのリクエストだけを断る"""
        tokens = await self._login(client)
        rotated = (await self._refresh(client, tokens["refresh_token"])).json()
        latest = (await self._refresh(client, rotated["refresh_token"])).json()

        replay = await self._refresh(client, tokens["refresh_token"])
        assert replay.status_code == 401

        after = await self._refresh(client, latest["refresh_token"])
        assert after.status_code == 200, after.text

    async def test_lost_response_is_recovered_with_the_old_token(
        self, client: AsyncClient, user: User, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """リフレッシュの応答が端末に届かなかったら、古いトークンでもう一度リフレッシュできる"""
        tokens = await self._login(client)
        # 応答が届かず、端末は後継トークンを受け取っていない
        await self._refresh(client, tokens["refresh_token"])

        # 時間をおいてからでもやり直せる
        monkeypatch.setattr(auth_router, "REFRESH_REUSE_GRACE_SECONDS", -1)
        retry = await self._refresh(client, tokens["refresh_token"])
        assert retry.status_code == 200, retry.text

        after = await self._refresh(client, retry.json()["refresh_token"])
        assert after.status_code == 200, after.text

    async def test_recovery_does_not_leave_two_usable_lineages(
        self,
        client: AsyncClient,
        db: AsyncSession,
        user: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """古いトークンで再発行を受けた側と元の後継を持つ側は、両方が使い続けることはできない"""
        monkeypatch.setattr(auth_router, "REFRESH_REUSE_GRACE_SECONDS", -1)
        tokens = await self._login(client)
        legit = (await self._refresh(client, tokens["refresh_token"])).json()
        # 盗まれた古いトークンで再発行を受け、そのまま使い続ける
        stolen = (await self._refresh(client, tokens["refresh_token"])).json()
        stolen_next = await self._refresh(client, stolen["refresh_token"])
        assert stolen_next.status_code == 200, stolen_next.text

        # 正規の端末が自分の後継を使った時点で再利用を検知し、盗んだ側のトークンも消える
        assert (await self._refresh(client, legit["refresh_token"])).status_code == 401
        assert (await db.execute(select(RefreshToken))).first() is None

    async def test_recovery_is_refused_after_logout(
        self, client: AsyncClient, user: User
    ) -> None:
        """ログアウトで後継を失効させたら、古いトークンでの再発行は受けられない"""
        tokens = await self._login(client)
        rotated = (await self._refresh(client, tokens["refresh_token"])).json()
        await client.post("/api/auth/logout", json={"refresh_token": rotated["refresh_token"]})

        assert (await self._refresh(client, tokens["refresh_token"])).status_code == 401

    async def test_stale_token_after_family_revocation_does_not_log_out_others(
        self, client: AsyncClient, user: User, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """全失効の後に別の端末が古いトークンを送っても、ログインし直した端末は巻き込まない。

        失効にとどめていたころは、古いトークンが届くたびに全失効が起き、端末どうしで交互にログアウトさせ合っていた。
        """
        device_a = await self._login(client)
        device_b = await self._login(client)
        rotated_a = (await self._refresh(client, device_a["refresh_token"])).json()
        latest_a = (await self._refresh(client, rotated_a["refresh_token"])).json()

        # 端末 A の古いトークンの再提示で全失効が起き、端末 A はログインし直す
        monkeypatch.setattr(auth_router, "REFRESH_REUSE_GRACE_SECONDS", -1)
        await self._refresh(client, device_a["refresh_token"])
        relogin_a = await self._login(client)

        # 端末 B は全失効前のトークンを持ったまま戻ってくる。B 自身は 401 になる
        for stale in (device_b["refresh_token"], latest_a["refresh_token"]):
            assert (await self._refresh(client, stale)).status_code == 401

        # ログインし直した端末 A は使い続けられる
        after = await self._refresh(client, relogin_a["refresh_token"])
        assert after.status_code == 200, after.text

    async def test_concurrent_refresh_keeps_only_one_lineage(
        self, client: AsyncClient, db: AsyncSession, user: User
    ) -> None:
        """同じトークンのリフレッシュが同時に届いたら両方に発行するが、片方を使った時点でもう片方は失効する"""
        tokens = await self._login(client)
        first, second = await asyncio.gather(
            *(self._refresh(client, tokens["refresh_token"]) for _ in range(2))
        )
        assert (first.status_code, second.status_code) == (200, 200)

        after = await self._refresh(client, first.json()["refresh_token"])
        assert after.status_code == 200, after.text

        other = (
            await db.execute(
                select(RefreshToken).where(
                    RefreshToken.token_hash == hash_token(second.json()["refresh_token"])
                )
            )
        ).scalar_one()
        assert other.is_revoked is True

    async def test_rejects_unknown_token(self, client: AsyncClient, user: User) -> None:
        from app.auth import create_refresh_token

        r = await client.post(
            "/api/auth/refresh", json={"refresh_token": create_refresh_token(user.id)}
        )
        assert r.status_code == 401

    async def test_rejects_access_token(self, client: AsyncClient, user: User) -> None:
        tokens = await self._login(client)
        r = await client.post(
            "/api/auth/refresh", json={"refresh_token": tokens["access_token"]}
        )
        assert r.status_code == 401


class TestLogout:
    async def test_revokes_the_refresh_token(self, client: AsyncClient, user: User) -> None:
        tokens = (
            await client.post(
                "/api/auth/login", json={"username": "tester", "password": TEST_PASSWORD}
            )
        ).json()

        assert (
            await client.post("/api/auth/logout", json={"refresh_token": tokens["refresh_token"]})
        ).status_code == 200

        r = await client.post(
            "/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        )
        assert r.status_code == 401

    async def test_is_idempotent_for_unknown_tokens(self, client: AsyncClient) -> None:
        r = await client.post("/api/auth/logout", json={"refresh_token": "never-issued"})
        assert r.status_code == 200


class TestChangePassword:
    async def test_changes_the_password(
        self, client: AsyncClient, user: User, auth_headers: dict
    ) -> None:
        r = await client.put(
            "/api/auth/me/password",
            headers=auth_headers,
            json={"current_password": TEST_PASSWORD, "new_password": "brand-new-pw"},
        )
        assert r.status_code == 204, r.text

        assert (
            await client.post(
                "/api/auth/login", json={"username": "tester", "password": "brand-new-pw"}
            )
        ).status_code == 200
        assert (
            await client.post(
                "/api/auth/login", json={"username": "tester", "password": TEST_PASSWORD}
            )
        ).status_code == 401

    async def test_rejects_wrong_current_password(
        self, client: AsyncClient, user: User, auth_headers: dict
    ) -> None:
        r = await client.put(
            "/api/auth/me/password",
            headers=auth_headers,
            json={"current_password": "not-my-password", "new_password": "brand-new-pw"},
        )
        assert r.status_code == 400

    async def test_revokes_existing_refresh_tokens(
        self, client: AsyncClient, user: User, auth_headers: dict
    ) -> None:
        tokens = (
            await client.post(
                "/api/auth/login", json={"username": "tester", "password": TEST_PASSWORD}
            )
        ).json()

        await client.put(
            "/api/auth/me/password",
            headers=auth_headers,
            json={"current_password": TEST_PASSWORD, "new_password": "brand-new-pw"},
        )

        r = await client.post(
            "/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        )
        assert r.status_code == 401

    async def test_requires_authentication(self, client: AsyncClient) -> None:
        r = await client.put(
            "/api/auth/me/password",
            json={"current_password": TEST_PASSWORD, "new_password": "brand-new-pw"},
        )
        assert r.status_code == 401
