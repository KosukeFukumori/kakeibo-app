"""データベース接続設定"""

from collections.abc import AsyncGenerator
from pathlib import Path

import sqlite_vec
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (AsyncSession, async_sessionmaker,
                                    create_async_engine)
from sqlalchemy.orm import DeclarativeBase

# データベースファイルのパス
DB_DIR = Path(__file__).parent.parent / "data"
DB_DIR.mkdir(exist_ok=True)
DATABASE_URL = f"sqlite+aiosqlite:///{DB_DIR}/kakeibo.db"

# ベクトル検索（sqlite-vec）専用DBファイルのパス。
# vec0 仮想テーブルを含むDBは拡張未対応のビューアーで開けないため、
# 業務データ（kakeibo.db）とは別ファイルに分離し vec スキーマとして ATTACH する。
VEC_DB_PATH = DB_DIR / "kakeibo_vec.db"

# 非同期エンジンの作成
engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine.sync_engine, "connect")
def _load_sqlite_extensions(dbapi_conn, connection_record):  # type: ignore[no-untyped-def]
    """sqlite-vec 拡張をロードし、ベクトルDBを ATTACH、WALモードを有効化"""
    # aiosqlite では dbapi_conn は AsyncAdapt_aiosqlite_connection であり
    # enable_load_extension を直接持たないため、内包する sqlite3.Connection を取得する
    raw = getattr(dbapi_conn, "_connection", dbapi_conn)
    raw = getattr(raw, "_connection", raw)
    raw.enable_load_extension(True)
    sqlite_vec.load(raw)
    raw.enable_load_extension(False)
    # ベクトル検索用DBを vec スキーマとして ATTACH（ファイルが無ければ自動作成）。
    # vec0 仮想テーブルはすべてこの vec スキーマ側に置く。
    raw.execute("ATTACH DATABASE ? AS vec", (str(VEC_DB_PATH),))
    # WALモード: 書き込み中でも読み取りがブロックされない（main / vec それぞれに設定）
    raw.execute("PRAGMA journal_mode=WAL")
    raw.execute("PRAGMA vec.journal_mode=WAL")
    # ロック競合時に即エラーとせず待機する（ドライバ既定に依存せず明示設定）。
    # 例: 取引名/商品名の再構築を同時実行すると同一 vec DB へ書き込みが集中するため。
    raw.execute("PRAGMA busy_timeout=15000")

# セッションファクトリ
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """SQLAlchemy 宣言的ベースクラス"""


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """DBセッションを提供する依存関係"""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def _drop_legacy_main_embedding_tables(session: AsyncSession) -> None:
    """旧構成で main.kakeibo.db 内に作られたベクトルテーブルを削除する（冪等）。

    ベクトルデータは vec スキーマ側で作り直すため、ここでは移送せず破棄する。
    これにより kakeibo.db から vec0 仮想テーブルが無くなり、拡張未対応のビューアーでも開けるようになる。
    """
    from sqlalchemy import text

    for table in ("transaction_embeddings", "description_embeddings", "description_embedding_map"):
        await session.execute(text(f"DROP TABLE IF EXISTS main.{table}"))  # noqa: S608
    await session.commit()


async def init_db() -> None:
    """マイグレーションを実行してDBスキーマを最新化する"""
    from app.migration_runner import run_migrations
    from app.services.embedding_store import (init_description_embedding_table,
                                              init_embedding_table)

    await run_migrations(engine)

    async with AsyncSessionLocal() as session:
        # 旧構成の main 側ベクトルテーブルを掃除（分離前DBからの移行対応・冪等）
        await _drop_legacy_main_embedding_tables(session)
        # sqlite-vec 仮想テーブルを vec スキーマ側に初期化（冪等）
        await init_embedding_table(session)
        await init_description_embedding_table(session)
