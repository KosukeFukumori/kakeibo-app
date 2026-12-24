"""マイグレーション適用前に SQLite データベースのバックアップを取得する。

`migrations/*.sql` はアプリ起動時に自動適用されるため、SQL の誤りやモデルとの乖離に気付いたときにはすでにデータが変換された後、という状況が起こりうる。
そこで未適用のマイグレーションがある場合に限り、適用直前のデータベースのスナップショットを `data/backups/` に残す。

スナップショットは SQLite のオンラインバックアップ API で取得する。
WAL モードではファイルを単純コピーしても未チェックポイントの変更が欠落しうるが、この API なら WAL の内容を含む一貫した状態が 1 ファイルに書き出される。
"""

from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# バックアップの既定の保存先（DB ファイルと同じディレクトリ配下）
BACKUP_DIR_NAME = "backups"

# 保持するバックアップの既定世代数（これを超えた古いものから削除する）
DEFAULT_KEEP = 10

_TRUE_VALUES = ("true", "1", "yes", "on")
_FALSE_VALUES = ("false", "0", "no", "off")


def is_backup_enabled() -> bool:
    """マイグレーション前バックアップが有効か（環境変数 MIGRATION_BACKUP_ENABLED、既定: 有効）"""
    value = os.getenv("MIGRATION_BACKUP_ENABLED", "").strip().lower()
    if value in _FALSE_VALUES:
        return False
    if value in _TRUE_VALUES or value == "":
        return True
    logger.warning("MIGRATION_BACKUP_ENABLED の値を解釈できません: %r（有効として扱います）", value)
    return True


def backup_keep_count() -> int:
    """保持する世代数（環境変数 MIGRATION_BACKUP_KEEP、0 以下なら無制限）"""
    value = os.getenv("MIGRATION_BACKUP_KEEP", "").strip()
    if not value:
        return DEFAULT_KEEP
    try:
        return int(value)
    except ValueError:
        logger.warning("MIGRATION_BACKUP_KEEP の値を解釈できません: %r（既定値 %d を使います）", value, DEFAULT_KEEP)
        return DEFAULT_KEEP


def backup_dir_for(db_path: Path) -> Path:
    """バックアップの保存先ディレクトリ（環境変数 MIGRATION_BACKUP_DIR で変更可能）"""
    configured = os.getenv("MIGRATION_BACKUP_DIR", "").strip()
    if configured:
        return Path(configured)
    return db_path.parent / BACKUP_DIR_NAME


def _backup_file_name(db_path: Path, label: str, now: datetime) -> str:
    return f"{db_path.stem}_{now.strftime('%Y%m%d-%H%M%S')}_before_{label}.db"


def _unique_destination(directory: Path, file_name: str) -> Path:
    """同名ファイルがある場合に連番を付けて衝突を避ける（同一秒内の再実行対策）"""
    dest = directory / file_name
    if not dest.exists():
        return dest
    stem, suffix = dest.stem, dest.suffix
    for i in range(2, 100):
        candidate = directory / f"{stem}-{i}{suffix}"
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"バックアップファイル名が決められません: {dest}")


def create_backup(db_path: Path, label: str) -> Path:
    """db_path のスナップショットを作成し、作成したファイルのパスを返す。

    label はファイル名に含める識別子で、これから適用するマイグレーションのバージョンを想定している。
    """
    directory = backup_dir_for(db_path)
    directory.mkdir(parents=True, exist_ok=True)
    dest = _unique_destination(directory, _backup_file_name(db_path, label, datetime.now()))

    source = sqlite3.connect(str(db_path))
    try:
        target = sqlite3.connect(str(dest))
        try:
            # sqlite3.Connection.backup は main スキーマのみを対象とするため、
            # ATTACH されたベクトル DB（kakeibo_vec.db）は含まれない。
            # ベクトルデータは取引データから再生成できるので、ここでは業務 DB だけを残す。
            source.backup(target)
        finally:
            target.close()
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    finally:
        source.close()

    logger.info("マイグレーション前バックアップを作成: %s (%d bytes)", dest, dest.stat().st_size)
    return dest


def prune_backups(db_path: Path, keep: int) -> list[Path]:
    """古いバックアップを削除し、削除したファイルの一覧を返す（keep が 0 以下なら何もしない）"""
    if keep <= 0:
        return []

    directory = backup_dir_for(db_path)
    if not directory.is_dir():
        return []

    backups = sorted(
        directory.glob(f"{db_path.stem}_*.db"),
        key=lambda p: (p.stat().st_mtime, p.name),
        reverse=True,
    )
    removed: list[Path] = []
    for old in backups[keep:]:
        try:
            old.unlink()
            removed.append(old)
            logger.info("古いバックアップを削除: %s", old)
        except OSError:
            logger.warning("古いバックアップを削除できませんでした: %s", old, exc_info=True)
    return removed


async def create_backup_async(db_path: Path, label: str) -> Path:
    """create_backup をスレッドで実行し、イベントループを塞がないようにする"""
    backup_path = await asyncio.to_thread(create_backup, db_path, label)
    await asyncio.to_thread(prune_backups, db_path, backup_keep_count())
    return backup_path
