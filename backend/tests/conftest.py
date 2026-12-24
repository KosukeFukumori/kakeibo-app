"""テスト全体で共有するフィクスチャ

本番コードは import 時に `backend/data/kakeibo.db` を指すエンジンを生成するが、ここで `app.database` のエンジン／セッションファクトリをインメモリ SQLite に差し替えるため、テスト中に実データベースへ触れることはない。

スキーマは `Base.metadata.create_all` ではなく本番と同じ `run_migrations()` で構築する。これによりマイグレーション SQL 自体もテスト対象に含まれる（モデル定義との乖離は tests/test_schema_drift.py が検出する）。
"""

from __future__ import annotations

import functools
import hashlib
import secrets
from collections.abc import AsyncGenerator, Awaitable, Callable
from datetime import date
from pathlib import Path

import pytest
import pytest_asyncio
import sqlite_vec
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (AsyncEngine, AsyncSession,
                                    async_sessionmaker, create_async_engine)

from app import database as app_database
from app.migration_runner import run_migrations
from app.models import (Account, AccountUser, ApiKey, Category, PaymentMethod,
                        User)


def _make_test_engine(db_dir: Path) -> AsyncEngine:
    """sqlite-vec をロードしたテスト用エンジンを生成する。

    インメモリ + StaticPool ではなく一時ファイルを使うのは、本番と同じ「セッションごとに独立したコネクション」を再現するため。単一コネクションを共有すると、バックグラウンドタスク（Embedding 生成など）がセッションを閉じる際の ROLLBACK が、リクエスト側の未コミットの変更まで巻き戻してしまう。
    """
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_dir}/test.db",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _load_extensions(dbapi_conn, connection_record):  # type: ignore[no-untyped-def]
        # 本番 (app/database.py) と同じ手順で sqlite-vec をロードし、
        # ベクトル用 DB を vec スキーマとして ATTACH する。
        raw = getattr(dbapi_conn, "_connection", dbapi_conn)
        raw = getattr(raw, "_connection", raw)
        raw.enable_load_extension(True)
        sqlite_vec.load(raw)
        raw.enable_load_extension(False)
        raw.execute("ATTACH DATABASE ? AS vec", (str(db_dir / "test_vec.db"),))
        raw.execute("PRAGMA journal_mode=WAL")
        raw.execute("PRAGMA vec.journal_mode=WAL")
        raw.execute("PRAGMA busy_timeout=15000")

    return engine


@pytest_asyncio.fixture
async def engine(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> AsyncGenerator[AsyncEngine, None]:
    """マイグレーション適用済みのテスト用エンジン（本番エンジンを差し替える）"""
    test_engine = _make_test_engine(tmp_path)
    await run_migrations(test_engine)

    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )

    # 本番の init_db() と同様、sqlite-vec の仮想テーブルを vec スキーマに用意する
    # （マイグレーション SQL では作られないため、ここで揃えないと取引削除などが失敗する）
    from app.services.embedding_store import (init_description_embedding_table,
                                              init_embedding_table)

    async with session_factory() as setup_session:
        await init_embedding_table(setup_session)
        await init_description_embedding_table(setup_session)
        await setup_session.commit()

    # `app.database` を参照する実装（get_db・バックグラウンドタスク等）を差し替える。
    monkeypatch.setattr(app_database, "engine", test_engine)
    monkeypatch.setattr(app_database, "AsyncSessionLocal", session_factory)
    # mcp_server は import 時に AsyncSessionLocal を束縛するため個別に差し替える。
    from app import mcp_server as app_mcp_server
    monkeypatch.setattr(app_mcp_server, "AsyncSessionLocal", session_factory)

    try:
        yield test_engine
    finally:
        await test_engine.dispose()


@pytest_asyncio.fixture
async def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """差し替え後のセッションファクトリ"""
    return app_database.AsyncSessionLocal


@pytest_asyncio.fixture
async def db(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncSession, None]:
    """サービス層テスト用の DB セッション"""
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncClient, None]:
    """FastAPI アプリを ASGI 直叩きする HTTP クライアント

    lifespan は起動しない（実 DB の init_db・seed を走らせないため）。
    get_db は本番と同じ「正常終了で commit・例外で rollback」の意味論で上書きする。
    """
    from app.main import app

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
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


# ---------------------------------------------------------------------------
# データ投入フィクスチャ
# ---------------------------------------------------------------------------


TEST_PASSWORD = "password123"


@functools.lru_cache(maxsize=1)
def _test_password_hash() -> str:
    """bcrypt は意図的に低速なため、テスト全体で1回だけハッシュ化して使い回す"""
    from app.auth import hash_password

    return hash_password(TEST_PASSWORD)


@pytest_asyncio.fixture
async def user(db: AsyncSession) -> User:
    """口座の owner となる管理者ユーザー"""
    u = User(username="tester", hashed_password=_test_password_hash(), is_admin=True)
    db.add(u)
    await db.commit()
    return u


@pytest_asyncio.fixture
async def other_user(db: AsyncSession) -> User:
    """どの口座にも属さない別ユーザー（権限分離の検証用）"""
    u = User(username="outsider", hashed_password=_test_password_hash(), is_admin=False)
    db.add(u)
    await db.commit()
    return u


@pytest_asyncio.fixture
async def account(db: AsyncSession, user: User) -> Account:
    """user が owner として紐づく口座（初期残高 100,000 円）"""
    acc = Account(name="テスト口座", initial_balance=100_000, sort_order=0)
    db.add(acc)
    await db.flush()
    db.add(AccountUser(account_id=acc.id, user_id=user.id, role="owner"))
    await db.commit()
    return acc


@pytest_asyncio.fixture
async def category(db: AsyncSession, account: Account) -> Category:
    cat = Category(account_id=account.id, name="食費", sort_order=0)
    db.add(cat)
    await db.commit()
    return cat


@pytest_asyncio.fixture
async def credit_card(db: AsyncSession, account: Account) -> PaymentMethod:
    """15日締め・翌月10日払いのクレジットカード"""
    pm = PaymentMethod(
        account_id=account.id,
        name="テストカード",
        type="credit_card",
        closing_day=15,
        settlement_day=10,
        settlement_offset_months=1,
        adjust_for_holiday=False,
    )
    db.add(pm)
    await db.commit()
    return pm


@pytest_asyncio.fixture
async def cash(db: AsyncSession, account: Account) -> PaymentMethod:
    pm = PaymentMethod(account_id=account.id, name="現金", type="cash")
    db.add(pm)
    await db.commit()
    return pm


@pytest.fixture
def auth_headers(user: User) -> dict[str, str]:
    """JWT アクセストークンの Authorization ヘッダー"""
    from app.auth import create_access_token

    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.fixture
def other_auth_headers(other_user: User) -> dict[str, str]:
    from app.auth import create_access_token

    return {"Authorization": f"Bearer {create_access_token(other_user.id)}"}


@pytest_asyncio.fixture
async def make_api_key(
    db: AsyncSession, user: User, account: Account
) -> Callable[..., Awaitable[str]]:
    """指定スコープの API キーを発行し、平文キーを返すファクトリ"""

    async def _make(*scopes: str, target_account: Account | None = None) -> str:
        raw = f"kk_{secrets.token_hex(32)}"
        db.add(
            ApiKey(
                user_id=user.id,
                account_id=(target_account or account).id,
                name=f"key-{','.join(scopes)}",
                key_hash=hashlib.sha256(raw.encode()).hexdigest(),
                scopes=",".join(scopes),
            )
        )
        await db.commit()
        return raw

    return _make


@pytest.fixture
def today() -> date:
    """テスト内で日付を組み立てる際の基準日"""
    from app.utils.date_utils import today_jst

    return today_jst()
