"""Embedding 再構築エンドポイント

GUIの検索精度向上のための裏方処理であり、外部連携（APIキー・MCP）で叩く用途がないため
require_account_jwt_only でAPIキー認証を拒否し、ログインユーザーのみに限定する。
"""

import asyncio
import dataclasses
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_account_jwt_only
from app.database import get_db
from app.models import Account, AppSettings, Transaction, User
from app.services.embedding_store import (
    generate_embedding,
    recreate_description_embedding_table,
    recreate_embedding_table,
    store_description_embedding,
    store_embedding,
)
from app.services.openai_client import LlmConfig, resolve_llm_config

logger = logging.getLogger(__name__)

sub_router = APIRouter(tags=["transactions"])


@dataclasses.dataclass
class _RebuildState:
    """Embedding 再構築の進捗を保持するデータクラス"""

    status: str = "running"  # running | done | canceled | error
    current: int = 0
    total: int = 0
    processed: int = 0
    errors: int = 0
    last_error: str = ""


# account_id → 進捗状態
_rebuild_states: dict[str, _RebuildState] = {}
# account_id → asyncio タスク
_rebuild_tasks: dict[str, asyncio.Task[None]] = {}


async def _rebuild_worker(
    account_id: str,
    config: LlmConfig,
    embedding_model: str,
) -> None:
    """バックグラウンドで全取引の Embedding を再生成するワーカー"""
    from app.database import AsyncSessionLocal

    state = _rebuild_states[account_id]
    try:
        async with AsyncSessionLocal() as db:
            tx_result = await db.execute(
                select(Transaction.id, Transaction.description).where(
                    and_(
                        Transaction.account_id == account_id,
                        Transaction.category_id.is_not(None),
                        Transaction.description.is_not(None),
                        Transaction.description != "",
                    )
                )
            )
            transactions = tx_result.fetchall()
            state.total = len(transactions)

            for i, (tx_id, tx_desc) in enumerate(transactions):
                if state.status == "canceled":
                    await db.commit()
                    return

                try:
                    embedding = await generate_embedding(
                        text_input=tx_desc,
                        config=config,
                        model=embedding_model,
                    )
                    # キャンセルチェック（API呼び出し後）
                    if state.status == "canceled":
                        await db.commit()
                        return
                    await store_embedding(db, tx_id, account_id, embedding)
                    # 1件ごとにcommitして書き込みロックを即解放する。
                    # （取引名/商品名の再構築を同時実行しても vec DB のロックを長時間保持しない）
                    await db.commit()
                    state.processed += 1
                except asyncio.CancelledError:
                    await db.commit()
                    raise
                except Exception as e:
                    state.errors += 1
                    state.last_error = str(e)
                    logger.warning("Embedding 生成スキップ: transaction_id=%s, error=%s", tx_id, e)

                state.current = i + 1

            await db.commit()
            state.status = "done"
            logger.info(
                "rebuild-embeddings 完了: account=%s, processed=%d, errors=%d",
                account_id, state.processed, state.errors,
            )
    except asyncio.CancelledError:
        state.status = "canceled"
        logger.info("rebuild-embeddings キャンセル: account=%s", account_id)
    except Exception as e:
        state.status = "error"
        state.last_error = str(e)
        logger.exception("rebuild-embeddings 失敗: account=%s", account_id)


@sub_router.post("/rebuild-embeddings/start")
async def start_rebuild_embeddings(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> dict[str, str]:
    """バックグラウンドで Embedding の再構築を開始する（即時リターン）"""
    _, account = ctx

    config = await resolve_llm_config(db)
    if config is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="LLM の認証情報が設定されていません",
        )

    em_model_row = await db.execute(
        select(AppSettings).where(AppSettings.key == "embedding_model")
    )
    em_model_setting = em_model_row.scalar_one_or_none()
    embedding_model = (
        em_model_setting.value
        if em_model_setting and em_model_setting.value
        else "text-embedding-3-small"
    )

    try:
        test_embedding = await generate_embedding(
            text_input="test",
            config=config,
            model=embedding_model,
        )
        detected_dims = len(test_embedding)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Embedding モデルへの接続に失敗しました: {e}",
        ) from e

    await recreate_embedding_table(db, detected_dims)

    existing_task = _rebuild_tasks.get(account.id)
    if existing_task and not existing_task.done():
        existing_task.cancel()

    _rebuild_states[account.id] = _RebuildState(status="running")
    _rebuild_tasks[account.id] = asyncio.create_task(
        _rebuild_worker(account.id, config, embedding_model)
    )

    return {"status": "started"}


@sub_router.post("/rebuild-embeddings/stop")
async def stop_rebuild_embeddings(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> dict[str, str]:
    """進行中の Embedding 再構築を中断する"""
    _, account = ctx

    task = _rebuild_tasks.get(account.id)
    if task and not task.done():
        task.cancel()

    state = _rebuild_states.get(account.id)
    if state and state.status == "running":
        state.status = "canceled"

    return {"status": "canceled"}


@sub_router.get("/rebuild-embeddings/progress")
async def get_rebuild_progress(
    account_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> StreamingResponse:
    """バックグラウンド Embedding 再構築の進捗を SSE でストリーミングする。"""
    _, account = ctx

    async def generate():
        while True:
            if await request.is_disconnected():
                break

            state = _rebuild_states.get(account.id)
            if state is None:
                yield "event: idle\ndata: {}\n\n"
                break

            data = json.dumps(
                {
                    "status": state.status,
                    "current": state.current,
                    "total": state.total,
                    "processed": state.processed,
                    "errors": state.errors,
                    "last_error": state.last_error,
                },
                ensure_ascii=False,
            )
            yield f"event: {state.status}\ndata: {data}\n\n"

            if state.status != "running":
                break

            await asyncio.sleep(0.5)

    return StreamingResponse(generate(), media_type="text/event-stream")


# ===========================================================================
# 商品名 Embedding 再構築
# ===========================================================================

# account_id → 進捗状態
_desc_rebuild_states: dict[str, _RebuildState] = {}
# account_id → asyncio タスク
_desc_rebuild_tasks: dict[str, asyncio.Task[None]] = {}


async def _desc_rebuild_worker(
    account_id: str,
    config: LlmConfig,
    embedding_model: str,
) -> None:
    """バックグラウンドでユニークな商品名の Embedding を生成するワーカー"""
    from sqlalchemy import distinct, union_all

    from app.database import AsyncSessionLocal
    from app.models import ReceiptImage, ReceiptItem

    state = _desc_rebuild_states[account_id]
    try:
        async with AsyncSessionLocal() as db:
            # 取引の description からユニーク値を取得
            tx_desc_query = (
                select(Transaction.description.label("name")).where(
                    and_(
                        Transaction.account_id == account_id,
                        Transaction.description.is_not(None),
                        Transaction.description != "",
                        Transaction.deleted_at.is_(None),
                    )
                )
            )
            # レシートアイテムの name からユニーク値を取得
            item_name_query = (
                select(ReceiptItem.name.label("name"))
                .join(ReceiptImage, ReceiptImage.id == ReceiptItem.receipt_image_id)
                .join(Transaction, Transaction.id == ReceiptImage.transaction_id)
                .where(
                    and_(
                        Transaction.account_id == account_id,
                        Transaction.deleted_at.is_(None),
                        ReceiptItem.name.is_not(None),
                        ReceiptItem.name != "",
                    )
                )
            )
            # 両方を UNION して DISTINCT
            combined = union_all(tx_desc_query, item_name_query).subquery()
            desc_result = await db.execute(
                select(distinct(combined.c.name))
            )
            descriptions = [row[0] for row in desc_result.fetchall()]
            state.total = len(descriptions)

            for i, desc in enumerate(descriptions):
                if state.status == "canceled":
                    await db.commit()
                    return

                try:
                    embedding = await generate_embedding(
                        text_input=desc,
                        config=config,
                        model=embedding_model,
                    )
                    # キャンセルチェック（API呼び出し後）
                    if state.status == "canceled":
                        await db.commit()
                        return
                    await store_description_embedding(db, account_id, desc, embedding)
                    # 1件ごとにcommitして書き込みロックを即解放する。
                    # （取引名/商品名の再構築を同時実行しても vec DB のロックを長時間保持しない）
                    await db.commit()
                    state.processed += 1
                except asyncio.CancelledError:
                    await db.commit()
                    raise
                except Exception as e:
                    state.errors += 1
                    state.last_error = str(e)
                    logger.warning("商品名 Embedding 生成スキップ: desc=%s, error=%s", desc, e)

                state.current = i + 1

            await db.commit()
            state.status = "done"
            logger.info(
                "rebuild-description-embeddings 完了: account=%s, processed=%d, errors=%d",
                account_id, state.processed, state.errors,
            )
    except asyncio.CancelledError:
        state.status = "canceled"
        logger.info("rebuild-description-embeddings キャンセル: account=%s", account_id)
    except Exception as e:
        state.status = "error"
        state.last_error = str(e)
        logger.exception("rebuild-description-embeddings 失敗: account=%s", account_id)


@sub_router.post("/rebuild-description-embeddings/start")
async def start_rebuild_description_embeddings(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> dict[str, str]:
    """バックグラウンドで商品名 Embedding の再構築を開始する"""
    _, account = ctx

    config = await resolve_llm_config(db)
    if config is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="LLM の認証情報が設定されていません",
        )

    em_model_row = await db.execute(
        select(AppSettings).where(AppSettings.key == "embedding_model")
    )
    em_model_setting = em_model_row.scalar_one_or_none()
    embedding_model = (
        em_model_setting.value
        if em_model_setting and em_model_setting.value
        else "text-embedding-3-small"
    )

    try:
        test_embedding = await generate_embedding(
            text_input="test",
            config=config,
            model=embedding_model,
        )
        detected_dims = len(test_embedding)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Embedding モデルへの接続に失敗しました: {e}",
        ) from e

    await recreate_description_embedding_table(db, detected_dims)

    existing_task = _desc_rebuild_tasks.get(account.id)
    if existing_task and not existing_task.done():
        existing_task.cancel()

    _desc_rebuild_states[account.id] = _RebuildState(status="running")
    _desc_rebuild_tasks[account.id] = asyncio.create_task(
        _desc_rebuild_worker(account.id, config, embedding_model)
    )

    return {"status": "started"}


@sub_router.post("/rebuild-description-embeddings/stop")
async def stop_rebuild_description_embeddings(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> dict[str, str]:
    """進行中の商品名 Embedding 再構築を中断する"""
    _, account = ctx

    task = _desc_rebuild_tasks.get(account.id)
    if task and not task.done():
        task.cancel()

    state = _desc_rebuild_states.get(account.id)
    if state and state.status == "running":
        state.status = "canceled"

    return {"status": "canceled"}


@sub_router.get("/rebuild-description-embeddings/progress")
async def get_desc_rebuild_progress(
    account_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> StreamingResponse:
    """商品名 Embedding 再構築の進捗を SSE でストリーミングする。"""
    _, account = ctx

    async def generate():
        while True:
            if await request.is_disconnected():
                break

            state = _desc_rebuild_states.get(account.id)
            if state is None:
                yield "event: idle\ndata: {}\n\n"
                break

            data = json.dumps(
                {
                    "status": state.status,
                    "current": state.current,
                    "total": state.total,
                    "processed": state.processed,
                    "errors": state.errors,
                    "last_error": state.last_error,
                },
                ensure_ascii=False,
            )
            yield f"event: {state.status}\ndata: {data}\n\n"

            if state.status != "running":
                break

            await asyncio.sleep(0.5)

    return StreamingResponse(generate(), media_type="text/event-stream")
