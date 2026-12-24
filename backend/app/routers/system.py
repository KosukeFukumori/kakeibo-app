"""システム情報エンドポイント"""

import importlib.metadata
import json
import time
from pathlib import Path

import httpx
from fastapi import APIRouter

router = APIRouter(prefix="/api/system", tags=["system"])

# backend/Dockerfile でフロントエンドと一括ビルドした際に配置される
# ビルド情報ファイル（コミットハッシュ・ビルド日時）
_BUILD_INFO_PATH = Path(__file__).resolve().parent.parent.parent / "build_info.json"

# PyPI チェック結果のキャッシュ（TTL: 24時間）
_cache: dict[str, object] = {}
_cache_expires_at: float = 0
_CACHE_TTL = 86400  # 24時間


async def _check_jpholiday_version() -> dict[str, object]:
    """jpholiday のインストール済みバージョンと PyPI 最新バージョンを比較する"""
    global _cache, _cache_expires_at

    now = time.time()
    if _cache and now < _cache_expires_at:
        return _cache

    installed = importlib.metadata.version("jpholiday")

    latest: str | None = None
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get("https://pypi.org/pypi/jpholiday/json")
            if resp.status_code == 200:
                latest = resp.json()["info"]["version"]
    except Exception:
        pass

    outdated = False
    if latest and installed != latest:
        outdated = True

    result: dict[str, object] = {
        "installed_version": installed,
        "latest_version": latest,
        "outdated": outdated,
    }

    _cache = result
    _cache_expires_at = now + _CACHE_TTL
    return result


@router.get("/version")
async def get_version_info() -> dict[str, str]:
    """バックエンド（フロントエンド同梱）のビルド情報を返す

    `docker compose up --build` 等でイメージをビルドした時点のコミットハッシュとビルド日時（UTC）。`build_info.json` が存在しないローカル開発環境（`uv run uvicorn ...` 直接起動）では 'dev' を返す。
    """
    try:
        data = json.loads(_BUILD_INFO_PATH.read_text())
        return {
            "version": str(data.get("version", "dev")),
            "build_time": str(data.get("build_time", "")),
        }
    except FileNotFoundError:
        return {"version": "dev", "build_time": ""}


@router.get("/warnings")
async def get_system_warnings() -> dict[str, object]:
    """システム警告を返す"""
    warnings: list[dict[str, str]] = []

    jpholiday_info = await _check_jpholiday_version()
    if jpholiday_info["outdated"]:
        installed = jpholiday_info["installed_version"]
        latest = jpholiday_info["latest_version"]
        warnings.append({
            "type": "jpholiday_outdated",
            "message": f"祝日判定ライブラリ(jpholiday)が古くなっています（{installed} → {latest}）。管理者に更新を依頼してください。",
        })

    return {"warnings": warnings}
