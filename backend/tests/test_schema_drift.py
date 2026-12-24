"""マイグレーション SQL と SQLAlchemy モデル定義の乖離を検出するテスト

このアプリは Alembic のような自動生成を使わず `migrations/*.sql` を手書きするため、モデルにカラムを足してマイグレーションを書き忘れる（またはその逆）事故が起きうる。
起動時には気付けず、実際にそのカラムを使うクエリが動いて初めて落ちるので、ここで構造的に検出する。
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.database import Base
from app.migration_runner import MIGRATIONS_DIR

# モデルを持たない運用テーブル（マイグレーション管理・ベクトル検索用）
_NON_MODEL_TABLES = {"schema_migrations"}


async def _table_columns(engine: AsyncEngine, table: str) -> set[str]:
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"PRAGMA table_info({table})"))
        return {row[1] for row in rows.fetchall()}


async def _existing_tables(engine: AsyncEngine) -> set[str]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table'")
        )
        return {row[0] for row in rows.fetchall()}


class TestMigrationsRun:
    async def test_all_migrations_are_applied(self, engine: AsyncEngine) -> None:
        async with engine.connect() as conn:
            rows = await conn.execute(text("SELECT version FROM schema_migrations"))
            applied = {row[0] for row in rows.fetchall()}
        on_disk = {f.stem for f in MIGRATIONS_DIR.glob("*.sql")}
        assert applied == on_disk

    async def test_migrations_are_idempotent(self, engine: AsyncEngine) -> None:
        """再実行しても失敗しない（起動のたびに run_migrations が走るため）"""
        from app.migration_runner import run_migrations

        await run_migrations(engine)

    async def test_migration_files_are_sequentially_numbered(self) -> None:
        versions = sorted(f.stem for f in MIGRATIONS_DIR.glob("*.sql"))
        numbers = [int(v.split("_")[0]) for v in versions]
        assert numbers == list(range(1, len(numbers) + 1)), (
            f"連番が飛んでいる、または重複しています: {versions}"
        )


class TestModelsMatchMigrations:
    async def test_every_model_table_exists(self, engine: AsyncEngine) -> None:
        tables = await _existing_tables(engine)
        model_tables = set(Base.metadata.tables)
        missing = model_tables - tables
        assert not missing, (
            f"モデルにあるがマイグレーションで作られていないテーブル: {sorted(missing)}"
        )

    @pytest.mark.parametrize("table_name", sorted(Base.metadata.tables))
    async def test_model_columns_exist_in_schema(
        self, engine: AsyncEngine, table_name: str
    ) -> None:
        actual = await _table_columns(engine, table_name)
        expected = {c.name for c in Base.metadata.tables[table_name].columns}
        missing = expected - actual
        assert not missing, (
            f"{table_name}: モデルにあるがDBに無いカラム {sorted(missing)}"
            "（マイグレーションの追加漏れ）"
        )

    @pytest.mark.parametrize("table_name", sorted(Base.metadata.tables))
    async def test_schema_columns_exist_in_model(
        self, engine: AsyncEngine, table_name: str
    ) -> None:
        actual = await _table_columns(engine, table_name)
        expected = {c.name for c in Base.metadata.tables[table_name].columns}
        extra = actual - expected
        assert not extra, (
            f"{table_name}: DBにあるがモデルに無いカラム {sorted(extra)}"
            "（モデルの追従漏れ、または不要カラムの削除漏れ）"
        )

    async def test_no_orphan_tables(self, engine: AsyncEngine) -> None:
        tables = {
            t for t in await _existing_tables(engine)
            if not t.startswith("sqlite_")
        }
        orphans = tables - set(Base.metadata.tables) - _NON_MODEL_TABLES
        assert not orphans, (
            f"対応するモデルが無いテーブル: {sorted(orphans)}"
        )

    async def test_not_null_constraints_match(self, engine: AsyncEngine) -> None:
        """NOT NULL の食い違いを検出する（モデルは必須なのにDBは NULL 可、など）"""
        mismatches: list[str] = []
        async with engine.connect() as conn:
            for table_name, table in Base.metadata.tables.items():
                rows = await conn.execute(text(f"PRAGMA table_info({table_name})"))
                db_notnull = {row[1]: bool(row[3]) for row in rows.fetchall()}
                for column in table.columns:
                    if column.name not in db_notnull:
                        continue
                    # 主キーは SQLite 側で暗黙に NOT NULL 扱いにならない場合があるため除外
                    if column.primary_key:
                        continue
                    if column.nullable == db_notnull[column.name]:
                        mismatches.append(
                            f"{table_name}.{column.name}: "
                            f"model nullable={column.nullable} / db NOT NULL={db_notnull[column.name]}"
                        )
        assert not mismatches, "NOT NULL 制約の不一致:\n" + "\n".join(mismatches)
