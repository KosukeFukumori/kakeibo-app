#!/usr/bin/env bash
# .env を読み込んで uvicorn を起動するスクリプト
set -a
[ -f .env ] && source .env
set +a

exec uv run uvicorn app.main:app --reload --host 0.0.0.0 --port "${PORT:-8000}"
