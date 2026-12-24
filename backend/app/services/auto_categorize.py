"""取引カテゴリ・支払方法の自動推測サービス（3段階フォールバック）"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AppSettings, Category, PaymentMethod, Transaction
from app.services.openai_client import (
    LlmConfig,
    TextPart,
    build_openai_client,
    resolve_llm_config,
    vertex_generate_structured,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 結果スキーマ
# ---------------------------------------------------------------------------


@dataclass
class SuggestResult:
    """推測結果"""

    category_id: str | None
    category_name: str | None
    payment_method_id: str | None
    payment_method_name: str | None
    confidence: str  # "high" | "medium" | "low"
    source: str  # "text_match" | "embedding" | "llm" | "none"


# ---------------------------------------------------------------------------
# ヘルパー
# ---------------------------------------------------------------------------


async def _get_setting(db: AsyncSession, key: str) -> str | None:
    """AppSettings から設定値を取得する"""
    result = await db.execute(select(AppSettings).where(AppSettings.key == key))
    row = result.scalar_one_or_none()
    return row.value if row and row.value else None


async def _resolve_names(
    db: AsyncSession,
    account_id: str,
    category_id: str | None,
    payment_method_id: str | None,
) -> tuple[str | None, str | None]:
    """category_id / payment_method_id から名前を解決する"""
    category_name: str | None = None
    if category_id:
        cat_result = await db.execute(
            select(Category.name).where(Category.id == category_id)
        )
        category_name = cat_result.scalar_one_or_none()

    pm_name: str | None = None
    if payment_method_id:
        pm_result = await db.execute(
            select(PaymentMethod.name).where(
                and_(
                    PaymentMethod.id == payment_method_id,
                    PaymentMethod.account_id == account_id,
                )
            )
        )
        pm_name = pm_result.scalar_one_or_none()

    return category_name, pm_name


# ---------------------------------------------------------------------------
# Phase 2: 1st — SQLテキストマッチ
# ---------------------------------------------------------------------------


async def suggest_by_text_match(
    db: AsyncSession,
    account_id: str,
    description: str,
    tx_type: str,
    max_results: int = 3,
) -> list[SuggestResult]:
    """SQLテキストマッチによるカテゴリ・支払方法の推測。

    完全一致 → 前方一致 → 部分一致の順で検索し、カテゴリ・支払方法をそれぞれ頑度順に最大 max_results 件返す。
    """
    desc = description.strip()
    if not desc:
        return []

    max_per_dim = min(max_results, 3)
    base_conditions = [
        Transaction.account_id == account_id,
        Transaction.type == tx_type,
        Transaction.category_id.is_not(None),
    ]

    match_patterns: list[str] = [
        desc,            # 完全一致
        f"{desc}%",      # 前方一致
        f"%{desc}%",     # 部分一致
    ]

    seen_cat_ids: set[str] = set()
    seen_pm_ids: set[str] = set()
    cat_results: list[SuggestResult] = []
    pm_results: list[SuggestResult] = []

    for pattern in match_patterns:
        if len(cat_results) >= max_per_dim and len(pm_results) >= max_per_dim:
            break
        cond = (
            Transaction.description.like(pattern)
            if "%" in pattern
            else Transaction.description == pattern
        )

        # カテゴリ：頑度順
        if len(cat_results) < max_per_dim:
            cat_rows = await db.execute(
                select(Transaction.category_id, func.count().label("cnt"))
                .where(and_(*base_conditions, cond))
                .group_by(Transaction.category_id)
                .order_by(func.count().desc())
                .limit(max_per_dim)
            )
            for category_id, _ in cat_rows.fetchall():
                if len(cat_results) >= max_per_dim:
                    break
                if not category_id or category_id in seen_cat_ids:
                    continue
                seen_cat_ids.add(category_id)
                category_name, _ = await _resolve_names(db, account_id, category_id, None)
                cat_results.append(SuggestResult(
                    category_id=category_id,
                    category_name=category_name,
                    payment_method_id=None,
                    payment_method_name=None,
                    confidence="high",
                    source="text_match",
                ))

        # 支払方法：頑度順
        if len(pm_results) < max_per_dim:
            pm_rows = await db.execute(
                select(Transaction.payment_method_id, func.count().label("cnt"))
                .where(and_(*base_conditions, cond, Transaction.payment_method_id.is_not(None)))
                .group_by(Transaction.payment_method_id)
                .order_by(func.count().desc())
                .limit(max_per_dim)
            )
            for payment_method_id, _ in pm_rows.fetchall():
                if len(pm_results) >= max_per_dim:
                    break
                if not payment_method_id or payment_method_id in seen_pm_ids:
                    continue
                seen_pm_ids.add(payment_method_id)
                _, pm_name = await _resolve_names(db, account_id, None, payment_method_id)
                pm_results.append(SuggestResult(
                    category_id=None,
                    category_name=None,
                    payment_method_id=payment_method_id,
                    payment_method_name=pm_name,
                    confidence="high",
                    source="text_match",
                ))

    return cat_results + pm_results


# ---------------------------------------------------------------------------
# Phase 3: 2nd — Embedding ベクトル検索
# ---------------------------------------------------------------------------


async def suggest_by_embedding(
    db: AsyncSession,
    account_id: str,
    description: str,
    tx_type: str,
    config: LlmConfig,
    embedding_model: str = "text-embedding-3-small",
    similarity_threshold: float = 0.95,
    max_results: int = 3,
) -> list[SuggestResult]:
    """ベクトル類似度検索によるカテゴリ・支払方法の推測。

    description の Embedding を生成し、過去の類似取引から頻度順で最大 max_results 件返す。
    """
    from collections import Counter

    from app.services.embedding_store import generate_embedding, search_similar

    desc = description.strip()
    if not desc:
        return []

    try:
        query_embedding = await generate_embedding(
            text_input=desc,
            config=config,
            model=embedding_model,
        )
    except Exception:
        logger.warning("Embedding 生成に失敗", exc_info=True)
        return []

    similar = await search_similar(db, account_id, query_embedding, similarity_threshold=similarity_threshold)
    if not similar:
        return []

    # 類似取引の transaction_id から category_id / payment_method_id を取得
    tx_ids = [s.transaction_id for s in similar]
    result = await db.execute(
        select(Transaction.category_id, Transaction.payment_method_id)
        .where(
            and_(
                Transaction.id.in_(tx_ids),
                Transaction.account_id == account_id,
                Transaction.type == tx_type,
                Transaction.category_id.is_not(None),
            )
        )
    )
    rows = result.fetchall()
    if not rows:
        return []

    # 頻度順で上位 max_results 件の組み合わせを返す
    counter: Counter[tuple[str | None, str | None]] = Counter(
        (row[0], row[1]) for row in rows
    )
    results: list[SuggestResult] = []
    for (category_id, payment_method_id), _ in counter.most_common(max_results):
        category_name, pm_name = await _resolve_names(
            db, account_id, category_id, payment_method_id
        )
        results.append(SuggestResult(
            category_id=category_id,
            category_name=category_name,
            payment_method_id=payment_method_id,
            payment_method_name=pm_name,
            confidence="medium",
            source="embedding",
        ))
    return results


# ---------------------------------------------------------------------------
# Phase 4: 3rd — LLM フォールバック
# ---------------------------------------------------------------------------

DEFAULT_SUGGEST_PROMPT = """\
あなたは家計簿アプリのアシスタントです。
取引の説明文から最も適切なカテゴリを推測してください。"""


class _LlmSuggestItem(BaseModel):
    """LLM が返す個別の推測候補"""

    category_id: str | None = None
    reasoning: str = ""


class _LlmSuggestOutput(BaseModel):
    """LLM が返す推測結果（Structured Output 用）"""

    candidates: list[_LlmSuggestItem] = []


async def suggest_by_llm(
    db: AsyncSession,
    account_id: str,
    description: str,
    tx_type: str,
    config: LlmConfig,
    model: str = "gpt-4o-mini",
    custom_prompt: str | None = None,
    max_results: int = 3,
) -> list[SuggestResult]:
    """LLM に推論させてカテゴリを推測する（3rd フォールバック）。支払い方法は対象外。"""
    import json

    # カテゴリ一覧を取得
    cat_result = await db.execute(
        select(Category.id, Category.name).where(
            Category.account_id == account_id
        )
    )
    categories = [{"id": r[0], "name": r[1]} for r in cat_result.fetchall()]

    if not categories:
        return []

    instruction = custom_prompt.strip() if custom_prompt and custom_prompt.strip() else DEFAULT_SUGGEST_PROMPT
    prompt = f"""{instruction}

## 利用可能なカテゴリ一覧
{json.dumps(categories, ensure_ascii=False)}

## 取引情報
- 説明: {description}
- 種別: {tx_type}（income=収入, expense=支出）

確度の高い順に最大{max_results}件の候補を JSON で返してください:
{{
  "candidates": [
    {{"category_id": "推測したカテゴリのID（不明な場合はnull）", "reasoning": "推測の理由（1文）"}}
  ]
}}"""

    try:
        parsed: _LlmSuggestOutput | None
        if config.provider == "vertex":
            vertex_parsed = await vertex_generate_structured(
                config,
                model=model,
                parts=[TextPart(text=prompt)],
                schema=_LlmSuggestOutput,
            )
            parsed = vertex_parsed if isinstance(vertex_parsed, _LlmSuggestOutput) else None
        else:
            client = build_openai_client(
                api_key=config.api_key, base_url=config.base_url, api_version=config.api_version
            )
            response = await client.with_options(max_retries=0).beta.chat.completions.parse(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                response_format=_LlmSuggestOutput,
                timeout=30,
            )
            parsed = response.choices[0].message.parsed
        if parsed is None:
            return []

        valid_cat_ids = {c["id"] for c in categories}
        results: list[SuggestResult] = []
        seen_ids: set[str] = set()
        for item in parsed.candidates[:max_results]:
            cid = item.category_id
            if not cid or cid not in valid_cat_ids or cid in seen_ids:
                continue
            seen_ids.add(cid)
            category_name, _ = await _resolve_names(db, account_id, cid, None)
            results.append(SuggestResult(
                category_id=cid,
                category_name=category_name,
                payment_method_id=None,
                payment_method_name=None,
                confidence="low",
                source="llm",
            ))
        return results
    except Exception:
        logger.warning("LLM フォールバックに失敗", exc_info=True)
        return []


# ---------------------------------------------------------------------------
# Phase 5: 統合エントリポイント
# ---------------------------------------------------------------------------


MAX_SUGGEST_RESULTS = 6


async def suggest_category(
    db: AsyncSession,
    account_id: str,
    description: str,
    tx_type: str,
    mode: str = "all",
) -> list[SuggestResult]:
    """3段階フォールバックで取引のカテゴリ・支払方法を推測する。

    確度の高い順に最大 MAX_SUGGEST_RESULTS 件返す。
    各フェーズの結果をマージし、(category_id, payment_method_id) が重複しない候補を返す。

    mode:
      - "all": 全フェーズ（テキストマッチ → Embedding → LLM）
      - "text_and_embedding": テキストマッチ + Embedding のみ
      - "llm": LLM のみ
    """
    # --- サジェスト機能が無効なら即返す ---
    suggest_enabled = await _get_setting(db, "suggest_enabled")
    if suggest_enabled == "false":
        return []

    results: list[SuggestResult] = []
    seen: set[tuple[str | None, str | None]] = set()

    def _merge(candidates: list[SuggestResult]) -> None:
        for c in candidates:
            if len(results) >= MAX_SUGGEST_RESULTS:
                return
            key = (c.category_id, c.payment_method_id)
            if key not in seen:
                seen.add(key)
                results.append(c)

    remaining = MAX_SUGGEST_RESULTS

    if mode in ("all", "text_and_embedding"):
        # --- 1st: テキストマッチ ---
        text_results = await suggest_by_text_match(
            db, account_id, description, tx_type, max_results=remaining,
        )
        _merge(text_results)
        remaining = MAX_SUGGEST_RESULTS - len(results)

        # --- 2nd: Embedding 検索 ---
        if remaining > 0:
            embedding_enabled = await _get_setting(db, "suggest_embedding_enabled")
            if embedding_enabled != "false":
                config = await resolve_llm_config(db)
                if config:
                    embedding_model = (
                        await _get_setting(db, "embedding_model") or "text-embedding-3-small"
                    )
                    similarity_threshold_str = await _get_setting(db, "embedding_similarity_threshold")
                    similarity_threshold = float(similarity_threshold_str) if similarity_threshold_str else 0.95
                    emb_results = await suggest_by_embedding(
                        db,
                        account_id,
                        description,
                        tx_type,
                        config=config,
                        embedding_model=embedding_model,
                        similarity_threshold=similarity_threshold,
                        max_results=remaining,
                    )
                    _merge(emb_results)

    if mode in ("all", "llm"):
        remaining = MAX_SUGGEST_RESULTS - len(results)
        if remaining > 0:
            # --- 3rd: LLM フォールバック ---
            llm_enabled = await _get_setting(db, "suggest_llm_enabled")
            if llm_enabled != "false":
                config = await resolve_llm_config(db)
                if config:
                    llm_model = (
                        await _get_setting(db, "suggest_llm_model")
                        or await _get_setting(db, "openai_model")
                        or "gpt-4o-mini"
                    )
                    suggest_prompt = await _get_setting(db, "suggest_llm_prompt")
                    llm_results = await suggest_by_llm(
                        db,
                        account_id,
                        description,
                        tx_type,
                        config=config,
                        model=llm_model,
                        custom_prompt=suggest_prompt,
                        max_results=remaining,
                    )
                    _merge(llm_results)

    return results
