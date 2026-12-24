# Stage 1: フロントエンドビルド + バージョン情報取得
FROM node:22-alpine AS frontend-builder

WORKDIR /app

# バージョン情報（コミットハッシュ）取得用
RUN apk add --no-cache git

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/. .
ARG VITE_PDF_SUGGEST_CONCURRENCY=10
RUN VITE_API_BASE_URL='' \
    VITE_PDF_SUGGEST_CONCURRENCY=$VITE_PDF_SUGGEST_CONCURRENCY \
    npm run build

# バックエンド全体のビルド情報（コミットハッシュ・ビルド日時）を JSON で書き出す
# .git はレイヤーに焼き込まず bind mount で参照のみ行う（npm run build のキャッシュも影響を受けない）
# .git が存在しないソース配布環境では "unknown" にフォールバックする
# （.git を直接 source に指定すると存在しない場合にビルド自体が失敗するため、
#   コンテキストルートをマウントして内部で有無を判定する）
RUN --mount=type=bind,source=.,target=/tmp/ctx,ro \
    mkdir -p /build-info && \
    GIT_COMMIT="$(git -C /tmp/ctx rev-parse --short HEAD 2>/dev/null || echo unknown)" && \
    printf '{"version":"%s","build_time":"%s"}' \
      "$GIT_COMMIT" \
      "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > /build-info/version.json

# Stage 2: バックエンド本体（フロントエンド静的ファイルを同梱）
FROM python:3.13-slim

WORKDIR /app

# ヘルスチェック用に curl、PDF解析用に poppler-utils + CJK対応データをインストール
RUN apt-get update && apt-get install -y --no-install-recommends curl poppler-utils poppler-data && rm -rf /var/lib/apt/lists/*

# uv をインストール
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

# プロジェクトファイルをコピー（uv.lock固定でビルドを再現可能にする）
COPY backend/pyproject.toml backend/uv.lock ./

# 依存関係をインストール（uv.lock通りに固定、開発依存は除外）
RUN uv sync --frozen --no-dev

# アプリケーションコードをコピー
COPY backend/migrations ./migrations
COPY backend/app ./app

# フロントエンドの静的ファイルとビルド情報を配置
COPY --from=frontend-builder /app/dist ./static
COPY --from=frontend-builder /build-info/version.json ./build_info.json

EXPOSE 8000

# --no-sync: 付けないと起動のたびに開発依存を PyPI から取得し、PyPI に届かないと起動できない
CMD ["uv", "run", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
