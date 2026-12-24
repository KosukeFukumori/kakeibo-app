"""マイグレーション実行エンジン"""

import logging
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db_backup import create_backup_async, is_backup_enabled

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).parent.parent / "migrations"


def _database_file(engine: AsyncEngine) -> Path | None:
    """エンジンが指す SQLite ファイルのパス（インメモリ DB の場合は None）"""
    database = engine.url.database
    if not database or database == ":memory:":
        return None
    return Path(database)


async def _backup_before_apply(engine: AsyncEngine, label: str) -> None:
    """マイグレーション適用前にデータベースのスナップショットを残す。

    バックアップに失敗した場合はマイグレーションを中止する。
    復旧手段がないままスキーマを変更するより、起動を止めて気付けるようにするほうが安全なため。
    """
    if not is_backup_enabled():
        logger.info("マイグレーション前バックアップは無効化されています（MIGRATION_BACKUP_ENABLED）")
        return

    db_path = _database_file(engine)
    if db_path is None or not db_path.exists() or db_path.stat().st_size == 0:
        logger.info("バックアップ対象のデータベースファイルがないためスキップします")
        return

    try:
        await create_backup_async(db_path, label)
    except Exception as exc:
        logger.exception("マイグレーション前バックアップに失敗しました")
        raise RuntimeError(
            "マイグレーション前のバックアップに失敗したため、マイグレーションを中止しました。"
            "保存先の空き容量と権限を確認してください。"
            "バックアップなしで続行する場合は環境変数 MIGRATION_BACKUP_ENABLED=false を設定してください。"
        ) from exc


async def run_migrations(engine: AsyncEngine) -> None:
    """migrations/ ディレクトリ内の SQL ファイルを順番に適用する"""
    logger.info("マイグレーション開始")

    async with engine.begin() as conn:
        # マイグレーション管理テーブルを作成
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
        """))

        # 適用済みバージョンを取得
        rows = await conn.execute(text("SELECT version FROM schema_migrations"))
        applied = {row[0] for row in rows.fetchall()}
        logger.info("適用済みマイグレーション数: %d", len(applied))

    pending = [f for f in sorted(MIGRATIONS_DIR.glob("*.sql")) if f.stem not in applied]
    if not pending:
        logger.info("マイグレーション: すべて適用済み（新規なし）")
        return

    logger.info("未適用のマイグレーション: %d 件", len(pending))

    # 新規データベース（適用済みが 1 件もない）ときは、守るべきデータがまだ無いのでバックアップしない。
    if applied:
        await _backup_before_apply(engine, pending[0].stem)

    # 未適用分は 1 つのトランザクションで適用する。
    # 途中で失敗したら全体をロールバックし、中途半端なスキーマを残さない。
    async with engine.begin() as conn:
        for migration_file in pending:
            version = migration_file.stem
            logger.info("適用中: %s", version)
            try:
                sql_content = migration_file.read_text(encoding="utf-8")
                for stmt in sql_content.split(";"):
                    stmt = stmt.strip()
                    if stmt:
                        await conn.execute(text(stmt))

                await conn.execute(
                    text("INSERT INTO schema_migrations (version) VALUES (:v)"),
                    {"v": version},
                )
                logger.info("完了: %s", version)
            except Exception:
                logger.exception("マイグレーション失敗: %s", version)
                raise

    logger.info("マイグレーション完了: %d 件適用", len(pending))
