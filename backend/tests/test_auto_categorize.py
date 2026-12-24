"""app.services.auto_categorize の結合テスト

LLM / Embedding は外部APIキーが未設定なら自動的にスキップされるため、ここでは DB だけで完結する 1段目（SQLテキストマッチ）と、統合エントリポイントのフォールバック制御を検証する。
"""

from datetime import date

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (Account, AppSettings, Category, PaymentMethod,
                        Transaction, User)
from app.services.auto_categorize import (MAX_SUGGEST_RESULTS,
                                          suggest_by_text_match,
                                          suggest_category)


@pytest.fixture
async def history(
    db: AsyncSession, user: User, account: Account, category: Category,
    cash: PaymentMethod
) -> dict:
    """推測の材料になる過去取引を用意する"""
    transport = Category(account_id=account.id, name="交通費", sort_order=1)
    db.add(transport)
    await db.flush()

    def tx(description: str, cat: Category, pm: PaymentMethod | None = None) -> None:
        db.add(Transaction(
            user_id=user.id, account_id=account.id, type="expense", amount=500,
            description=description, transaction_date=date(2026, 3, 1),
            category_id=cat.id, payment_method_id=pm.id if pm else None,
        ))

    # 「サンプルカフェ」は食費が優勢（3件 vs 1件）
    tx("サンプルカフェ", category, cash)
    tx("サンプルカフェ", category, cash)
    tx("サンプルカフェ", category)
    tx("サンプルカフェ", transport)
    # 前方一致・部分一致用
    tx("サンプルカフェ中央店", category, cash)
    tx("駅前サンプルカフェ", category)
    await db.commit()
    return {"food": category, "transport": transport, "cash": cash}


class TestSuggestByTextMatch:
    async def test_returns_nothing_without_history(
        self, db: AsyncSession, account: Account
    ) -> None:
        assert await suggest_by_text_match(db, account.id, "未知の店", "expense") == []

    async def test_returns_nothing_for_blank_description(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        assert await suggest_by_text_match(db, account.id, "   ", "expense") == []

    async def test_suggests_the_most_frequent_category_first(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        results = await suggest_by_text_match(db, account.id, "サンプルカフェ", "expense")
        categories = [r for r in results if r.category_id]
        assert categories[0].category_id == history["food"].id

    async def test_resolves_display_names(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        results = await suggest_by_text_match(db, account.id, "サンプルカフェ", "expense")
        assert any(r.category_name == "食費" for r in results)

    async def test_marks_text_matches_as_high_confidence(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        results = await suggest_by_text_match(db, account.id, "サンプルカフェ", "expense")
        assert results
        assert all(r.confidence == "high" and r.source == "text_match" for r in results)

    async def test_suggests_payment_method_too(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        results = await suggest_by_text_match(db, account.id, "サンプルカフェ", "expense")
        assert any(r.payment_method_id == history["cash"].id for r in results)

    async def test_matches_by_prefix_when_no_exact_match(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        results = await suggest_by_text_match(db, account.id, "サンプルカフェ中央", "expense")
        assert any(r.category_id == history["food"].id for r in results)

    async def test_does_not_cross_transaction_types(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        assert await suggest_by_text_match(db, account.id, "サンプルカフェ", "income") == []

    async def test_does_not_cross_accounts(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        assert await suggest_by_text_match(db, "another-account", "サンプルカフェ", "expense") == []

    async def test_respects_max_results(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        results = await suggest_by_text_match(
            db, account.id, "サンプルカフェ", "expense", max_results=1
        )
        assert len([r for r in results if r.category_id]) <= 1

    async def test_does_not_repeat_the_same_category(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        results = await suggest_by_text_match(db, account.id, "サンプルカフェ", "expense")
        ids = [r.category_id for r in results if r.category_id]
        assert len(ids) == len(set(ids))


class TestSuggestCategory:
    async def test_returns_text_match_results(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        results = await suggest_category(db, account.id, "サンプルカフェ", "expense")
        assert any(r.source == "text_match" for r in results)

    async def test_returns_nothing_when_disabled(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        db.add(AppSettings(key="suggest_enabled", value="false"))
        await db.commit()
        assert await suggest_category(db, account.id, "サンプルカフェ", "expense") == []

    async def test_caps_the_number_of_results(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        results = await suggest_category(db, account.id, "サンプルカフェ", "expense")
        assert len(results) <= MAX_SUGGEST_RESULTS

    async def test_llm_only_mode_skips_text_match(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        """mode='llm' ではテキストマッチを使わない（LLM未設定なので空になる）"""
        results = await suggest_category(db, account.id, "サンプルカフェ", "expense", mode="llm")
        assert results == []

    async def test_text_and_embedding_mode_still_uses_text_match(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        results = await suggest_category(
            db, account.id, "サンプルカフェ", "expense", mode="text_and_embedding"
        )
        assert any(r.source == "text_match" for r in results)

    async def test_candidates_are_unique_by_category_and_method(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        results = await suggest_category(db, account.id, "サンプルカフェ", "expense")
        keys = [(r.category_id, r.payment_method_id) for r in results]
        assert len(keys) == len(set(keys))

    async def test_unknown_description_yields_no_suggestion(
        self, db: AsyncSession, account: Account, history: dict
    ) -> None:
        assert await suggest_category(db, account.id, "ぜんぜん知らない店", "expense") == []
