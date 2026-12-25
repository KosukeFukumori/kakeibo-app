"""FastAPI アプリケーションのエントリポイント"""

import logging
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.applications import Starlette

from app.database import AsyncSessionLocal, init_db
from app.mcp_server import build_mcp_asgi_app, mount_mcp_app
from app.routers import (accounts, api_keys, app_settings, auth, balance,
                         categories, monthly_generate, payment_methods,
                         pdf_import, receipts, recurring, recurring_reminder,
                         reports, scopes, settlements, system, transactions,
                         users)
from app.seed import run_seed
from app.services.ldap_directory import ldap_settings
from app.services.oidc_provider import oidc_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """アプリ起動時・終了時の処理"""
    # LDAP と SSO の設定の不足は、ログインされてから気付くのではなく起動時にエラーにする
    ldap = ldap_settings()
    logging.getLogger(__name__).info(
        "LDAP ログイン: %s", f"有効 ({ldap.url})" if ldap else "無効"
    )
    oidc = oidc_settings()
    logging.getLogger(__name__).info(
        "SSO ログイン: %s", f"有効 ({oidc.issuer})" if oidc else "無効"
    )

    # テーブルを作成
    await init_db()

    # 初期データを投入
    async with AsyncSessionLocal() as session:
        try:
            await run_seed(session)
            await session.commit()
        except Exception:
            await session.rollback()
            raise

    # MCPサーバー（/mcp にマウント）のセッション管理タスクを起動する。
    # マウントされたサブASGIアプリはASGI lifespanイベントを直接受け取らないため、
    # ここで明示的にそのlifespanコンテキストに入る必要がある。
    mcp_asgi_app: Starlette = app.state.mcp_asgi_app
    async with mcp_asgi_app.router.lifespan_context(mcp_asgi_app):
        yield

    await app.state.mcp_http_client.aclose()


# 環境変数 ENABLE_API_DOCS で /docs・/redoc・/openapi.json の公開可否を切り替える。
# 外部公開時に API 全仕様が下調べに使われないよう、Docker 本番運用では既定で無効化する
# （docker-compose.yml 側でデフォルト false に設定）。
# コード上のデフォルトはローカル開発の利便性を優先し true とする。
_enable_api_docs = os.getenv("ENABLE_API_DOCS", "true").strip().lower() in ("true", "1", "yes", "on")

app = FastAPI(
    title="家計簿 API",
    description="夫婦2人用の家計簿アプリバックエンド API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if _enable_api_docs else None,
    redoc_url="/redoc" if _enable_api_docs else None,
    openapi_url="/openapi.json" if _enable_api_docs else None,
)

# CORS 設定
# 本番環境では環境変数で許可するオリジンを指定すること
allowed_origins_env = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000")
allowed_origins = [origin.strip() for origin in allowed_origins_env.split(",")]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ルーターを登録
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(system.router)
app.include_router(receipts.admin_router)
app.include_router(scopes.router)
app.include_router(app_settings.router)
app.include_router(accounts.router)

# 口座スコープ付きルーター（プレフィックス: /api/accounts/{account_id}/...）
_ACCOUNT_PREFIX = "/api/accounts/{account_id}"
app.include_router(transactions.router, prefix=_ACCOUNT_PREFIX)
app.include_router(categories.router, prefix=_ACCOUNT_PREFIX)
app.include_router(payment_methods.router, prefix=_ACCOUNT_PREFIX)
app.include_router(recurring.router, prefix=_ACCOUNT_PREFIX)
app.include_router(settlements.router, prefix=_ACCOUNT_PREFIX)
app.include_router(balance.router, prefix=_ACCOUNT_PREFIX)
app.include_router(pdf_import.router, prefix=_ACCOUNT_PREFIX)
app.include_router(monthly_generate.router, prefix=_ACCOUNT_PREFIX)
app.include_router(reports.router, prefix=_ACCOUNT_PREFIX)
app.include_router(receipts.router, prefix=_ACCOUNT_PREFIX)
app.include_router(api_keys.router, prefix=_ACCOUNT_PREFIX)
app.include_router(recurring_reminder.router, prefix=_ACCOUNT_PREFIX)

# MCPサーバー（APIキー認証で取引機能を公開）。実体は /mcp にマウントされる。
# APIキーは口座に紐づいているため、口座IDはURLではなくキー自体から解決される。
_mcp_asgi_app = build_mcp_asgi_app(app)
app.state.mcp_asgi_app = _mcp_asgi_app
mount_mcp_app(app, "/mcp", _mcp_asgi_app)


@app.get("/health")
async def health_check() -> dict:
    """ヘルスチェックエンドポイント"""
    return {"status": "ok"}


# backend/Dockerfile でフロントエンドを同梱ビルドした場合のみ静的ファイルを配信する。
# ローカル開発（`npm run dev` を別途起動）では static/ が存在しないためスキップされる。
_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

if _STATIC_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=_STATIC_DIR / "assets"), name="assets")

    # ENABLE_API_DOCS=false の場合、docs/redoc/openapi.json は FastAPI 側にルートが
    # 存在しなくなりこの SPA フォールバックに到達するが、ここで明示的に 404 を返すため
    # index.html への意図しないフォールバックは発生しない。
    _NON_SPA_PATHS = {"docs", "redoc", "openapi.json", "health"}

    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str) -> FileResponse:
        """SPA のクライアントサイドルーティング用フォールバック

        /api/* および FastAPI 標準エンドポイントには触れず、それ以外のパスはビルド済みフロントエンドのファイル（存在すればそのまま、なければ index.html）を返す。
        """
        if full_path.startswith("api/") or full_path in _NON_SPA_PATHS:
            raise HTTPException(status_code=404)

        candidate = (_STATIC_DIR / full_path).resolve()
        if candidate.is_relative_to(_STATIC_DIR) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_STATIC_DIR / "index.html")
