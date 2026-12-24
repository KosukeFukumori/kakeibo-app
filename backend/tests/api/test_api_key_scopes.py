"""APIキー認証とスコープ制御の結合テスト

スコープはLLM経由の誤操作から既存データを守る最後の砦なので、「許可されること」だけでなく「拒否されること」を重点的に検証する。
"""

from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import database as app_database
from app.models import Account, Category, User


def key_headers(raw_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {raw_key}"}


@pytest.fixture
def tx_url(account: Account) -> str:
    return f"/api/accounts/{account.id}/transactions"


@pytest.fixture
def payload(today, category: Category) -> dict:
    return {
        "type": "expense",
        "amount": 500,
        "category_id": category.id,
        "description": "テスト",
        "transaction_date": today.isoformat(),
    }


class TestApiKeyAuthentication:
    async def test_valid_key_is_accepted(
        self, client: AsyncClient, tx_url: str, make_api_key, today
    ) -> None:
        raw = await make_api_key("transactions:read")
        r = await client.get(
            tx_url, headers=key_headers(raw), params={"month": today.strftime("%Y-%m")}
        )
        assert r.status_code == 200, r.text

    async def test_unknown_key_is_rejected(
        self, client: AsyncClient, tx_url: str, today
    ) -> None:
        r = await client.get(
            tx_url,
            headers=key_headers("kk_" + "0" * 64),
            params={"month": today.strftime("%Y-%m")},
        )
        assert r.status_code == 401

    async def test_key_records_last_used_at(
        self, client: AsyncClient, tx_url: str, make_api_key, db, today
    ) -> None:
        from sqlalchemy import select

        from app.models import ApiKey

        raw = await make_api_key("transactions:read")
        await client.get(
            tx_url, headers=key_headers(raw), params={"month": today.strftime("%Y-%m")}
        )
        await db.commit()  # API 側のコミットを読み直す
        stored = (await db.execute(select(ApiKey))).scalars().first()
        assert stored is not None and stored.last_used_at is not None

    async def test_key_cannot_be_used_on_another_account(
        self, client: AsyncClient, db, user: User, make_api_key, today
    ) -> None:
        """APIキーは発行元の口座に固定されている"""
        from app.models import AccountUser

        second = Account(name="第2口座", initial_balance=0)
        db.add(second)
        await db.flush()
        db.add(AccountUser(account_id=second.id, user_id=user.id, role="owner"))
        await db.commit()

        raw = await make_api_key("transactions:read")  # 第1口座に紐づくキー
        r = await client.get(
            f"/api/accounts/{second.id}/transactions",
            headers=key_headers(raw),
            params={"month": today.strftime("%Y-%m")},
        )
        assert r.status_code == 403


class TestScopeEnforcement:
    async def test_read_scope_allows_reading(
        self, client: AsyncClient, tx_url: str, make_api_key, today
    ) -> None:
        raw = await make_api_key("transactions:read")
        r = await client.get(
            tx_url, headers=key_headers(raw), params={"month": today.strftime("%Y-%m")}
        )
        assert r.status_code == 200

    async def test_read_scope_forbids_writing(
        self, client: AsyncClient, tx_url: str, make_api_key, payload: dict
    ) -> None:
        raw = await make_api_key("transactions:read")
        r = await client.post(tx_url, headers=key_headers(raw), json=payload)
        assert r.status_code == 403

    async def test_write_scope_allows_creating(
        self, client: AsyncClient, tx_url: str, make_api_key, payload: dict
    ) -> None:
        raw = await make_api_key("transactions:write")
        r = await client.post(tx_url, headers=key_headers(raw), json=payload)
        assert r.status_code == 201, r.text

    async def test_write_scope_forbids_updating(
        self, client: AsyncClient, tx_url: str, make_api_key, payload: dict, auth_headers: dict
    ) -> None:
        """新規登録は許可しつつ既存データの書き換えは防ぐ、という分離が効いていること"""
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        raw = await make_api_key("transactions:write")
        r = await client.put(
            f"{tx_url}/{created['id']}", headers=key_headers(raw), json={"amount": 9_999}
        )
        assert r.status_code == 403

    async def test_write_scope_forbids_deleting(
        self, client: AsyncClient, tx_url: str, make_api_key, payload: dict, auth_headers: dict
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        raw = await make_api_key("transactions:write")
        r = await client.delete(f"{tx_url}/{created['id']}", headers=key_headers(raw))
        assert r.status_code == 403

    async def test_update_scope_allows_updating(
        self, client: AsyncClient, tx_url: str, make_api_key, payload: dict, auth_headers: dict
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        raw = await make_api_key("transactions:update")
        r = await client.put(
            f"{tx_url}/{created['id']}", headers=key_headers(raw), json={"amount": 9_999}
        )
        assert r.status_code == 200, r.text

    async def test_update_scope_forbids_deleting(
        self, client: AsyncClient, tx_url: str, make_api_key, payload: dict, auth_headers: dict
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        raw = await make_api_key("transactions:update")
        r = await client.delete(f"{tx_url}/{created['id']}", headers=key_headers(raw))
        assert r.status_code == 403

    async def test_delete_scope_allows_deleting(
        self, client: AsyncClient, tx_url: str, make_api_key, payload: dict, auth_headers: dict
    ) -> None:
        created = (await client.post(tx_url, headers=auth_headers, json=payload)).json()
        raw = await make_api_key("transactions:delete")
        r = await client.delete(f"{tx_url}/{created['id']}", headers=key_headers(raw))
        assert r.status_code == 204, r.text

    async def test_transaction_scope_does_not_grant_settings_access(
        self, client: AsyncClient, account: Account, make_api_key
    ) -> None:
        """スコープの名前空間をまたいだ昇格が起きないこと"""
        raw = await make_api_key("transactions:read")
        r = await client.post(
            f"/api/accounts/{account.id}/categories",
            headers=key_headers(raw),
            json={"name": "勝手に作ったカテゴリ"},
        )
        assert r.status_code == 403

    async def test_settings_scope_does_not_grant_transaction_writes(
        self, client: AsyncClient, tx_url: str, make_api_key, payload: dict
    ) -> None:
        raw = await make_api_key("settings:read")
        r = await client.post(tx_url, headers=key_headers(raw), json=payload)
        assert r.status_code == 403

    async def test_wildcard_scope_grants_everything(
        self, client: AsyncClient, tx_url: str, make_api_key, payload: dict
    ) -> None:
        raw = await make_api_key("*")
        created = await client.post(tx_url, headers=key_headers(raw), json=payload)
        assert created.status_code == 201, created.text
        assert (
            await client.delete(f"{tx_url}/{created.json()['id']}", headers=key_headers(raw))
        ).status_code == 204

    async def test_multiple_scopes_are_all_honoured(
        self, client: AsyncClient, tx_url: str, make_api_key, payload: dict
    ) -> None:
        raw = await make_api_key("transactions:read", "transactions:write")
        assert (
            await client.post(tx_url, headers=key_headers(raw), json=payload)
        ).status_code == 201
        assert (
            await client.get(
                tx_url, headers=key_headers(raw), params={"month": payload["transaction_date"][:7]}
            )
        ).status_code == 200


class TestJwtOnlyEndpoints:
    """APIキーでの自己昇格（キーでキーを発行する等）を防ぐ経路の検証"""

    async def test_api_key_cannot_list_api_keys(
        self, client: AsyncClient, account: Account, make_api_key
    ) -> None:
        raw = await make_api_key("*")
        r = await client.get(f"/api/accounts/{account.id}/api-keys", headers=key_headers(raw))
        assert r.status_code == 403

    async def test_api_key_cannot_issue_new_api_keys(
        self, client: AsyncClient, account: Account, make_api_key
    ) -> None:
        raw = await make_api_key("*")
        r = await client.post(
            f"/api/accounts/{account.id}/api-keys",
            headers=key_headers(raw),
            json={"name": "自己昇格キー", "scopes": ["*"]},
        )
        assert r.status_code == 403

    async def test_jwt_user_can_manage_api_keys(
        self, client: AsyncClient, account: Account, auth_headers: dict
    ) -> None:
        r = await client.post(
            f"/api/accounts/{account.id}/api-keys",
            headers=auth_headers,
            json={"name": "正規キー", "scopes": ["transactions:read"]},
        )
        assert r.status_code == 201, r.text
        assert r.json()["key"].startswith("kk_")

    async def test_api_key_cannot_list_scopes(
        self, client: AsyncClient, make_api_key
    ) -> None:
        raw = await make_api_key("*")
        assert (await client.get("/api/scopes", headers=key_headers(raw))).status_code == 403


class TestApiKeyIssuance:
    async def test_plaintext_key_is_returned_only_once(
        self, client: AsyncClient, account: Account, auth_headers: dict
    ) -> None:
        created = await client.post(
            f"/api/accounts/{account.id}/api-keys",
            headers=auth_headers,
            json={"name": "一度きり", "scopes": ["transactions:read"]},
        )
        raw = created.json()["key"]

        listed = await client.get(f"/api/accounts/{account.id}/api-keys", headers=auth_headers)
        assert all(raw not in str(item) for item in listed.json())

    @pytest.mark.parametrize(
        "scopes",
        [["transactions:admin"], ["not-a-scope"], [], ["transactions:read", "bogus"]],
    )
    async def test_rejects_invalid_scopes(
        self, client: AsyncClient, account: Account, auth_headers: dict, scopes: list
    ) -> None:
        r = await client.post(
            f"/api/accounts/{account.id}/api-keys",
            headers=auth_headers,
            json={"name": "不正スコープ", "scopes": scopes},
        )
        assert r.status_code == 422


@pytest_asyncio.fixture
async def client_without_teardown_commit(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncClient, None]:
    """`get_db()` の後片付けで commit しない HTTP クライアント。

    FastAPI は `yield` 依存関係の後片付けをレスポンス送信後に実行するため、本番ではその commit が「クライアントが 2xx を受け取った後」に走る。
    ASGI 直叩きのテストでは後片付けまで待ってから assert してしまい、この時間差を再現できない。
    そこで後片付けの commit を落とし、「エンドポイント自身が commit しているか」だけを判定できるようにする。
    """
    from app.main import app

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
                await session.rollback()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[app_database.get_db] = _override_get_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as http_client:
            yield http_client
    finally:
        app.dependency_overrides.clear()


class TestApiKeyMutationsAreCommittedBeforeResponding:
    """発行・失効・スコープ変更がレスポンス時点で確定していることを検証する。

    これらのエンドポイントは `get_db()` の後片付けでの commit に任せず自分で commit する。
    FastAPI は `yield` 依存関係の後片付けをレスポンス送信後に実行するため、commit を任せるとクライアントが 2xx を受け取った直後のリクエストで「失効済みのキーがまだ通る」時間帯が生まれる。
    """

    async def test_revocation_does_not_rely_on_teardown_commit(
        self,
        client_without_teardown_commit: AsyncClient,
        account: Account,
        auth_headers: dict,
        make_api_key,
        db,
    ) -> None:
        """後片付けの commit が無くても、失効がレコードに反映されていること"""
        from sqlalchemy import select

        from app.models import ApiKey

        await make_api_key("transactions:read")
        key_id = (await db.execute(select(ApiKey.id))).scalar_one()

        revoked = await client_without_teardown_commit.delete(
            f"/api/accounts/{account.id}/api-keys/{key_id}", headers=auth_headers
        )
        assert revoked.status_code == 204

        await db.rollback()  # 自セッションのスナップショットを捨てて読み直す
        remaining = (
            await db.execute(select(ApiKey.id).where(ApiKey.id == key_id))
        ).scalar_one_or_none()
        assert remaining is None, "失効が後片付けの commit に依存している"

    async def test_issuance_does_not_rely_on_teardown_commit(
        self,
        client_without_teardown_commit: AsyncClient,
        account: Account,
        auth_headers: dict,
        db,
    ) -> None:
        """後片付けの commit が無くても、発行したキーがレコードに残っていること"""
        from sqlalchemy import select

        from app.models import ApiKey

        created = await client_without_teardown_commit.post(
            f"/api/accounts/{account.id}/api-keys",
            headers=auth_headers,
            json={"name": "発行", "scopes": ["transactions:read"]},
        )
        assert created.status_code == 201, created.text

        await db.rollback()
        stored = (
            await db.execute(select(ApiKey.id).where(ApiKey.id == created.json()["id"]))
        ).scalar_one_or_none()
        assert stored is not None, "発行が後片付けの commit に依存している"

    async def test_scope_update_does_not_rely_on_teardown_commit(
        self,
        client_without_teardown_commit: AsyncClient,
        account: Account,
        auth_headers: dict,
        make_api_key,
        db,
    ) -> None:
        """後片付けの commit が無くても、スコープ変更がレコードに反映されていること"""
        from sqlalchemy import select

        from app.models import ApiKey

        await make_api_key("transactions:read", "transactions:write")
        # ORM インスタンスを rollback 越しに持ち回すと遅延リフレッシュが走るため、値だけを取り出す。
        key_id = (await db.execute(select(ApiKey.id))).scalar_one()

        updated = await client_without_teardown_commit.patch(
            f"/api/accounts/{account.id}/api-keys/{key_id}",
            headers=auth_headers,
            json={"scopes": ["transactions:read"]},
        )
        assert updated.status_code == 200, updated.text

        await db.rollback()
        scopes = (
            await db.execute(select(ApiKey.scopes).where(ApiKey.id == key_id))
        ).scalar_one()
        assert scopes == "transactions:read", "スコープ変更が後片付けの commit に依存している"

    async def test_revoked_key_is_rejected_on_next_request(
        self, client: AsyncClient, account: Account, auth_headers: dict, tx_url: str, today
    ) -> None:
        created = await client.post(
            f"/api/accounts/{account.id}/api-keys",
            headers=auth_headers,
            json={"name": "失効させるキー", "scopes": ["transactions:read"]},
        )
        raw = created.json()["key"]
        key_id = created.json()["id"]

        before = await client.get(
            tx_url, headers=key_headers(raw), params={"month": today.strftime("%Y-%m")}
        )
        assert before.status_code == 200, before.text

        revoked = await client.delete(
            f"/api/accounts/{account.id}/api-keys/{key_id}", headers=auth_headers
        )
        assert revoked.status_code == 204

        after = await client.get(
            tx_url, headers=key_headers(raw), params={"month": today.strftime("%Y-%m")}
        )
        assert after.status_code == 401, after.text

    async def test_revoked_key_row_is_committed(
        self, client: AsyncClient, account: Account, auth_headers: dict, db
    ) -> None:
        """失効後に別セッションから見てもレコードが消えていること"""
        from sqlalchemy import select

        from app.models import ApiKey

        created = await client.post(
            f"/api/accounts/{account.id}/api-keys",
            headers=auth_headers,
            json={"name": "失効させるキー", "scopes": ["transactions:read"]},
        )
        key_id = created.json()["id"]

        await client.delete(
            f"/api/accounts/{account.id}/api-keys/{key_id}", headers=auth_headers
        )

        result = await db.execute(select(ApiKey).where(ApiKey.id == key_id))
        assert result.scalar_one_or_none() is None

    async def test_newly_issued_key_works_immediately(
        self, client: AsyncClient, account: Account, auth_headers: dict, tx_url: str, today
    ) -> None:
        created = await client.post(
            f"/api/accounts/{account.id}/api-keys",
            headers=auth_headers,
            json={"name": "発行直後のキー", "scopes": ["transactions:read"]},
        )
        raw = created.json()["key"]

        r = await client.get(
            tx_url, headers=key_headers(raw), params={"month": today.strftime("%Y-%m")}
        )
        assert r.status_code == 200, r.text

    async def test_narrowed_scope_takes_effect_immediately(
        self, client: AsyncClient, account: Account, auth_headers: dict, tx_url: str,
        payload: dict, today
    ) -> None:
        """スコープを read のみに絞ったら、次のリクエストから書き込みが拒否されること"""
        created = await client.post(
            f"/api/accounts/{account.id}/api-keys",
            headers=auth_headers,
            json={"name": "絞るキー", "scopes": ["transactions:read", "transactions:write"]},
        )
        raw = created.json()["key"]
        key_id = created.json()["id"]

        wrote = await client.post(tx_url, headers=key_headers(raw), json=payload)
        assert wrote.status_code == 201, wrote.text

        narrowed = await client.patch(
            f"/api/accounts/{account.id}/api-keys/{key_id}",
            headers=auth_headers,
            json={"scopes": ["transactions:read"]},
        )
        assert narrowed.status_code == 200, narrowed.text

        denied = await client.post(tx_url, headers=key_headers(raw), json=payload)
        assert denied.status_code == 403, denied.text

        still_reads = await client.get(
            tx_url, headers=key_headers(raw), params={"month": today.strftime("%Y-%m")}
        )
        assert still_reads.status_code == 200
