"""app.services.llm_parser の書類種別判定まわりの単体テスト（DB・LLM 非依存）"""

from app.services.llm_parser import (
    DEFAULT_SYSTEM_PROMPT,
    LlmParsedResult,
    LlmParsedTransaction,
    _build_system_prompt,
    _convert_to_result,
)


class TestBuildSystemPrompt:
    def test_default_prompt_includes_document_type_instruction(self) -> None:
        prompt = _build_system_prompt(None)
        assert prompt.startswith(DEFAULT_SYSTEM_PROMPT.rstrip())
        assert "document_type" in prompt

    def test_custom_prompt_also_includes_document_type_instruction(self) -> None:
        """管理画面でプロンプトを差し替えても、レシート判定の指示は失われない"""
        prompt = _build_system_prompt("独自のプロンプト")
        assert prompt.startswith("独自のプロンプト")
        assert "document_type" in prompt


class TestConvertToResult:
    def test_document_type_is_carried_over(self) -> None:
        parsed = LlmParsedResult(
            document_type="receipt",
            items=[
                LlmParsedTransaction(
                    transaction_date="2026-09-01", description="牛乳", amount=200
                )
            ],
            total_amount=200,
        )
        assert _convert_to_result(parsed).document_type == "receipt"

    def test_document_type_defaults_to_card_statement(self) -> None:
        """LLM が種別を返さなかった場合は従来どおりカード明細として扱う"""
        parsed = LlmParsedResult.model_validate({"items": []})
        assert _convert_to_result(parsed).document_type == "card_statement"
