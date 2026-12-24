"""マイグレーション適用前のバックアップ取得を検証するテスト

`migrations/*.sql` は起動時に自動適用されるため、適用前の状態をファイルとして残せているかはデータ保全の要になる。
実際の migrations/ ではなく一時ディレクトリに用意した SQL を使い、「既存 DB に新しいマイグレーションが増えた」状況を再現する。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app import db_backup, migration_runner
from app.migration_runner import run_migrations


def _make_engine(db_dir: Path) -> AsyncEngine:
    """バックアップ検証用のシンプルなエンジン（sqlite-vec は不要なのでロードしない）"""
    return create_async_engine(
        f"sqlite+aiosqlite:///{db_dir}/kakeibo.db",
        connect_args={"check_same_thread": False},
    )


def _write_migration(migrations_dir: Path, version: str, sql: str) -> Path:
    path = migrations_dir / f"{version}.sql"
    path.write_text(sql, encoding="utf-8")
    return path


@pytest.fixture
def migrations_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """MIGRATIONS_DIR を一時ディレクトリに差し替える"""
    directory = tmp_path / "migrations"
    directory.mkdir()
    monkeypatch.setattr(migration_runner, "MIGRATIONS_DIR", directory)
    return directory


@pytest.fixture
def db_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "data"
    directory.mkdir()
    return directory


def _backups(db_dir: Path) -> list[Path]:
    return sorted((db_dir / "backups").glob("*.db"))


async def _insert_row(engine: AsyncEngine, name: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO memo (name) VALUES (:n)"), {"n": name})


async def _apply_initial(migrations_dir: Path, engine: AsyncEngine) -> None:
    """1 本目のマイグレーションを適用し、データを 1 件入れた「既存 DB」を作る"""
    _write_migration(
        migrations_dir,
        "0001_initial",
        "CREATE TABLE memo (id INTEGER PRIMARY KEY, name TEXT NOT NULL);",
    )
    await run_migrations(engine)
    await _insert_row(engine, "既存データ")


class TestBackupOnMigration:
    async def test_fresh_database_is_not_backed_up(
        self, migrations_dir: Path, db_dir: Path
    ) -> None:
        """新規 DB（適用済み 0 件）では守るべきデータがないのでバックアップしない"""
        engine = _make_engine(db_dir)
        try:
            await _apply_initial(migrations_dir, engine)
        finally:
            await engine.dispose()

        assert _backups(db_dir) == []

    async def test_backup_is_created_before_pending_migration(
        self, migrations_dir: Path, db_dir: Path
    ) -> None:
        """未適用のマイグレーションがあるときは適用前のスナップショットが残る"""
        engine = _make_engine(db_dir)
        try:
            await _apply_initial(migrations_dir, engine)
            _write_migration(migrations_dir, "0002_add_note", "ALTER TABLE memo ADD COLUMN note TEXT;")
            await run_migrations(engine)
        finally:
            await engine.dispose()

        backups = _backups(db_dir)
        assert len(backups) == 1
        assert "before_0002_add_note" in backups[0].name

        # バックアップは適用前のスキーマ（note カラムなし）とデータを保持している
        backup_engine = create_async_engine(f"sqlite+aiosqlite:///{backups[0]}")
        try:
            async with backup_engine.connect() as conn:
                columns = {row[1] for row in (await conn.execute(text("PRAGMA table_info(memo)"))).fetchall()}
                names = [row[0] for row in (await conn.execute(text("SELECT name FROM memo"))).fetchall()]
        finally:
            await backup_engine.dispose()

        assert "note" not in columns
        assert names == ["既存データ"]

    async def test_no_backup_when_everything_is_applied(
        self, migrations_dir: Path, db_dir: Path
    ) -> None:
        """未適用がなければ（通常の再起動）バックアップは増えない"""
        engine = _make_engine(db_dir)
        try:
            await _apply_initial(migrations_dir, engine)
            await run_migrations(engine)
        finally:
            await engine.dispose()

        assert _backups(db_dir) == []

    async def test_backup_can_be_disabled(
        self, migrations_dir: Path, db_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MIGRATION_BACKUP_ENABLED", "false")
        engine = _make_engine(db_dir)
        try:
            await _apply_initial(migrations_dir, engine)
            _write_migration(migrations_dir, "0002_add_note", "ALTER TABLE memo ADD COLUMN note TEXT;")
            await run_migrations(engine)
        finally:
            await engine.dispose()

        assert _backups(db_dir) == []

    async def test_backup_dir_is_configurable(
        self, migrations_dir: Path, db_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        custom_dir = tmp_path / "custom-backups"
        monkeypatch.setenv("MIGRATION_BACKUP_DIR", str(custom_dir))
        engine = _make_engine(db_dir)
        try:
            await _apply_initial(migrations_dir, engine)
            _write_migration(migrations_dir, "0002_add_note", "ALTER TABLE memo ADD COLUMN note TEXT;")
            await run_migrations(engine)
        finally:
            await engine.dispose()

        assert len(list(custom_dir.glob("*.db"))) == 1

    async def test_migration_is_aborted_when_backup_fails(
        self, migrations_dir: Path, db_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """バックアップを取れないときはスキーマを変更せず中止する"""

        def _fail(db_path: Path, label: str) -> Path:
            raise OSError("No space left on device")

        engine = _make_engine(db_dir)
        try:
            await _apply_initial(migrations_dir, engine)
            _write_migration(migrations_dir, "0002_add_note", "ALTER TABLE memo ADD COLUMN note TEXT;")
            monkeypatch.setattr(db_backup, "create_backup", _fail)

            with pytest.raises(RuntimeError, match="バックアップ"):
                await run_migrations(engine)

            async with engine.connect() as conn:
                columns = {row[1] for row in (await conn.execute(text("PRAGMA table_info(memo)"))).fetchall()}
                applied = {row[0] for row in (await conn.execute(text("SELECT version FROM schema_migrations"))).fetchall()}
        finally:
            await engine.dispose()

        assert "note" not in columns
        assert applied == {"0001_initial"}


class TestBackupRetention:
    async def test_old_backups_are_pruned(
        self, migrations_dir: Path, db_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """保持世代数を超えた古いバックアップは削除される"""
        monkeypatch.setenv("MIGRATION_BACKUP_KEEP", "2")
        engine = _make_engine(db_dir)
        try:
            await _apply_initial(migrations_dir, engine)
            for i in range(2, 6):
                _write_migration(
                    migrations_dir, f"{i:04d}_add_col", f"ALTER TABLE memo ADD COLUMN col{i} TEXT;"
                )
                await run_migrations(engine)
        finally:
            await engine.dispose()

        backups = _backups(db_dir)
        assert len(backups) == 2
        # 残るのは新しい 2 世代
        assert any("before_0005_add_col" in b.name for b in backups)
        assert any("before_0004_add_col" in b.name for b in backups)

    async def test_keep_zero_means_unlimited(
        self, migrations_dir: Path, db_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MIGRATION_BACKUP_KEEP", "0")
        engine = _make_engine(db_dir)
        try:
            await _apply_initial(migrations_dir, engine)
            for i in range(2, 5):
                _write_migration(
                    migrations_dir, f"{i:04d}_add_col", f"ALTER TABLE memo ADD COLUMN col{i} TEXT;"
                )
                await run_migrations(engine)
        finally:
            await engine.dispose()

        assert len(_backups(db_dir)) == 3


class TestBackupSettings:
    def test_defaults(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("MIGRATION_BACKUP_ENABLED", raising=False)
        monkeypatch.delenv("MIGRATION_BACKUP_KEEP", raising=False)
        monkeypatch.delenv("MIGRATION_BACKUP_DIR", raising=False)

        assert db_backup.is_backup_enabled() is True
        assert db_backup.backup_keep_count() == db_backup.DEFAULT_KEEP
        assert db_backup.backup_dir_for(Path("/data/kakeibo.db")) == Path("/data/backups")

    @pytest.mark.parametrize("value", ["false", "0", "no", "off", "FALSE"])
    def test_disabled_values(self, monkeypatch: pytest.MonkeyPatch, value: str) -> None:
        monkeypatch.setenv("MIGRATION_BACKUP_ENABLED", value)
        assert db_backup.is_backup_enabled() is False

    def test_invalid_keep_falls_back_to_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MIGRATION_BACKUP_KEEP", "たくさん")
        assert db_backup.backup_keep_count() == db_backup.DEFAULT_KEEP
