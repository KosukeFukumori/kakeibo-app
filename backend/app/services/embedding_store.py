"""Embedding の生成・保存・ベクトル検索サービス（sqlite-vec 利用）"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.openai_client import LlmConfig, build_openai_client, vertex_embed

logger = logging.getLogger(__name__)

# sqlite-vec テーブル作成 DDL（起動時に一度だけ実行）。
# 業務データ（main）と分離するため、すべて vec スキーマ側に作成する。
_CREATE_VEC_TABLE_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS vec.transaction_embeddings USING vec0(
    transaction_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    embedding FLOAT[{dims}]
)
"""

_CREATE_DESC_VEC_TABLE_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS vec.description_embeddings USING vec0(
    rowid INTEGER PRIMARY KEY,
    account_id TEXT NOT NULL,
    embedding FLOAT[{dims}]
)
"""

# 商品名マッピングテーブル（sqlite-vec 仮想テーブルではTEXTカラムの検索が制限されるため分離）
_CREATE_DESC_MAP_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS vec.description_embedding_map (
    rowid INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL,
    description TEXT NOT NULL,
    UNIQUE(account_id, description)
)
"""

# デフォルト設定
DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
DEFAULT_EMBEDDING_DIMENSIONS = 1536


# ---------------------------------------------------------------------------
# データクラス
# ---------------------------------------------------------------------------


@dataclass
class SimilarTransaction:
    """ベクトル検索で見つかった類似取引"""

    transaction_id: str
    distance: float


# ---------------------------------------------------------------------------
# テーブル初期化（起動時に呼ぶ）
# ---------------------------------------------------------------------------


async def init_embedding_table(db: AsyncSession, dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS) -> None:
    """transaction_embeddings テーブルを作成する（冪等）"""
    sql = _CREATE_VEC_TABLE_SQL.format(dims=dimensions)
    await db.execute(text(sql))
    await db.commit()


async def recreate_embedding_table(db: AsyncSession, dimensions: int) -> None:
    """transaction_embeddings テーブルを指定次元数で作り直す。

    モデル変更後に Embedding の全再構築を行う場合に呼ぶ。
    既存データはすべて削除される。
    """
    await db.execute(text("DROP TABLE IF EXISTS vec.transaction_embeddings"))
    sql = _CREATE_VEC_TABLE_SQL.format(dims=dimensions)
    await db.execute(text(sql))
    await db.commit()


async def init_description_embedding_table(db: AsyncSession, dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS) -> None:
    """description_embeddings テーブルとマッピングテーブルを作成する（冪等）"""
    await db.execute(text(_CREATE_DESC_MAP_TABLE_SQL))
    sql = _CREATE_DESC_VEC_TABLE_SQL.format(dims=dimensions)
    await db.execute(text(sql))
    await db.commit()


async def recreate_description_embedding_table(db: AsyncSession, dimensions: int) -> None:
    """description_embeddings テーブルを指定次元数で作り直す。"""
    await db.execute(text("DROP TABLE IF EXISTS vec.description_embeddings"))
    await db.execute(text("DROP TABLE IF EXISTS vec.description_embedding_map"))
    await db.execute(text(_CREATE_DESC_MAP_TABLE_SQL))
    sql = _CREATE_DESC_VEC_TABLE_SQL.format(dims=dimensions)
    await db.execute(text(sql))
    await db.commit()


# ---------------------------------------------------------------------------
# Embedding 生成
# ---------------------------------------------------------------------------


async def generate_embedding(
    text_input: str,
    config: LlmConfig,
    model: str = DEFAULT_EMBEDDING_MODEL,
    dimensions: int | None = None,
) -> list[float]:
    """LLM プロバイダに応じて Embedding ベクトルを生成する（OpenAI Embedding API / Vertex AI ネイティブ）。"""
    if config.provider == "vertex":
        return await vertex_embed(config, model=model, text=text_input, dimensions=dimensions)

    client = build_openai_client(
        api_key=config.api_key, base_url=config.base_url, api_version=config.api_version
    )
    # encoding_format を "float" に明示する。
    # OpenAI SDK の既定は "base64" だが、OpenRouter 等の互換プロバイダ経由の
    # 一部モデル（例: google/gemini-embedding-001）は base64 応答を正しく返せず、
    # 200 かつデータ空（"No embedding data received"）になることがあるため。
    response = await client.embeddings.create(
        model=model, input=text_input, encoding_format="float"
    )
    return response.data[0].embedding


# ---------------------------------------------------------------------------
# 保存
# ---------------------------------------------------------------------------


async def store_embedding(
    db: AsyncSession,
    transaction_id: str,
    account_id: str,
    embedding: list[float],
) -> None:
    """ベクトルを transaction_embeddings テーブルに upsert する。"""
    # sqlite-vec の仮想テーブルでは INSERT OR REPLACE が使えないため、
    # 既存行を DELETE してから INSERT する
    vec_bytes = _floats_to_bytes(embedding)
    await db.execute(
        text("DELETE FROM vec.transaction_embeddings WHERE transaction_id = :tid"),
        {"tid": transaction_id},
    )
    await db.execute(
        text(
            "INSERT INTO vec.transaction_embeddings"
            " (transaction_id, account_id, embedding)"
            " VALUES (:tid, :aid, :emb)"
        ),
        {"tid": transaction_id, "aid": account_id, "emb": vec_bytes},
    )


async def delete_embedding(db: AsyncSession, transaction_id: str) -> None:
    """transaction_embeddings から指定の取引のベクトルを削除する。"""
    await db.execute(
        text("DELETE FROM vec.transaction_embeddings WHERE transaction_id = :tid"),
        {"tid": transaction_id},
    )


async def store_description_embedding(
    db: AsyncSession,
    account_id: str,
    description: str,
    embedding: list[float],
) -> None:
    """商品名のベクトルを description_embeddings テーブルに保存する。"""
    vec_bytes = _floats_to_bytes(embedding)
    # マッピングテーブルに INSERT OR IGNORE して rowid を取得
    await db.execute(
        text(
            "INSERT OR IGNORE INTO vec.description_embedding_map (account_id, description)"
            " VALUES (:aid, :desc)"
        ),
        {"aid": account_id, "desc": description},
    )
    row = await db.execute(
        text(
            "SELECT rowid FROM vec.description_embedding_map"
            " WHERE account_id = :aid AND description = :desc"
        ),
        {"aid": account_id, "desc": description},
    )
    row_id = row.scalar_one()
    # ベクトルテーブルを upsert
    await db.execute(
        text("DELETE FROM vec.description_embeddings WHERE rowid = :rid"),
        {"rid": row_id},
    )
    await db.execute(
        text(
            "INSERT INTO vec.description_embeddings (rowid, account_id, embedding)"
            " VALUES (:rid, :aid, :emb)"
        ),
        {"rid": row_id, "aid": account_id, "emb": vec_bytes},
    )


async def search_similar_descriptions(
    db: AsyncSession,
    account_id: str,
    query_embedding: list[float],
    limit: int = 10,
    similarity_threshold: float = 0.70,
) -> list[tuple[str, float]]:
    """商品名ベクトル類似度検索。(description, distance) のリストを返す。"""
    l2_threshold = math.sqrt(2.0 * (1.0 - similarity_threshold))
    vec_bytes = _floats_to_bytes(query_embedding)
    result = await db.execute(
        text(
            "SELECT rowid, distance"
            " FROM vec.description_embeddings"
            " WHERE account_id = :aid"
            "   AND embedding MATCH :emb"
            "   AND k = :k"
            " ORDER BY distance"
        ),
        {"aid": account_id, "emb": vec_bytes, "k": limit},
    )
    rows = result.fetchall()
    if not rows:
        return []

    filtered = [(row[0], row[1]) for row in rows if row[1] <= l2_threshold]
    if not filtered:
        return []

    row_ids = [r[0] for r in filtered]
    placeholders = ",".join(str(rid) for rid in row_ids)
    map_result = await db.execute(
        text(f"SELECT rowid, description FROM vec.description_embedding_map WHERE rowid IN ({placeholders})"),  # noqa: S608
    )
    id_to_desc = {r[0]: r[1] for r in map_result.fetchall()}

    return [(id_to_desc[rid], dist) for rid, dist in filtered if rid in id_to_desc]


def _floats_to_bytes(floats: list[float]) -> bytes:
    """float リストを little-endian float32 バイト列に変換する"""
    import struct
    return struct.pack(f"<{len(floats)}f", *floats)


# ---------------------------------------------------------------------------
# 検索
# ---------------------------------------------------------------------------


async def search_similar(
    db: AsyncSession,
    account_id: str,
    query_embedding: list[float],
    limit: int = 5,
    similarity_threshold: float = 0.95,  # AppSettings の embedding_similarity_threshold で上書き可能（コサイン類似度）
) -> list[SimilarTransaction]:
    """ベクトル類似度検索で近い取引を返す。

    similarity_threshold はコサイン類似度（0.0〜1.0、大きいほど厳密）。
    内部では L2 距離に変換して sqlite-vec に渡す。
    """
    # コサイン類似度 → L2 距離: d = sqrt(2 * (1 - cos_sim))
    l2_threshold = math.sqrt(2.0 * (1.0 - similarity_threshold))
    vec_bytes = _floats_to_bytes(query_embedding)
    result = await db.execute(
        text(
            "SELECT transaction_id, distance"
            " FROM vec.transaction_embeddings"
            " WHERE account_id = :aid"
            "   AND embedding MATCH :emb"
            "   AND k = :k"
            " ORDER BY distance"
        ),
        {"aid": account_id, "emb": vec_bytes, "k": limit},
    )
    rows = result.fetchall()
    return [
        SimilarTransaction(transaction_id=row[0], distance=row[1])
        for row in rows
        if row[1] <= l2_threshold
    ]
