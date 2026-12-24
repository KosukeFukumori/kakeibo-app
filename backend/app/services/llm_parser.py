"""LLM を使ったカード明細 PDF パーサー（OpenAI Responses API / Vertex AI ネイティブ）"""

import base64
import logging
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from openai import AsyncOpenAI
from openai.lib.streaming.responses import _responses as _openai_responses_stream
from pydantic import BaseModel

from app.services.openai_client import (
    FilePart,
    ImagePart,
    LlmConfig,
    TextPart,
    build_openai_client,
    vertex_generate_structured,
    vertex_stream_structured,
)

logger = logging.getLogger(__name__)


# LiteLLM 等のプロキシが送出する `response.keep_alive` イベントを OpenAI SDK の
# ストリーミング状態機械が認識できず RuntimeError を投げる問題への回避策。
# 該当イベントを受信したら状態を変更せず無視する。
_ResponseStreamState = _openai_responses_stream.ResponseStreamState
if not getattr(_ResponseStreamState, "_keep_alive_patch_applied", False):
    _original_handle_event = _ResponseStreamState.handle_event

    def _patched_handle_event(self: Any, event: Any) -> Any:
        if getattr(event, "type", None) == "response.keep_alive":
            return []
        return _original_handle_event(self, event)

    _ResponseStreamState.handle_event = _patched_handle_event  # type: ignore[assignment]
    _ResponseStreamState._keep_alive_patch_applied = True  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Structured Output 用 Pydantic モデル
# ---------------------------------------------------------------------------


class LlmParsedTransaction(BaseModel):
    """LLM が返す明細 1 件"""

    transaction_date: str  # YYYY-MM-DD
    description: str
    amount: int  # 正の整数（円）


DocumentType = Literal["card_statement", "receipt", "other"]


class LlmParsedResult(BaseModel):
    """LLM が返す PDF 解析結果"""

    # ストリーミング中に早く判明するよう先頭に置く
    document_type: DocumentType = "card_statement"
    items: list[LlmParsedTransaction]
    settlement_date: str | None = None  # YYYY-MM（引き落とし年月）
    total_amount: int = 0  # 合計請求額


# ---------------------------------------------------------------------------
# 結果をアプリ内部形式に変換
# ---------------------------------------------------------------------------


@dataclass
class ParsedItem:
    """PDF から解析した明細 1 件"""

    transaction_date: date
    description: str
    amount: int
    default_import: bool = True


@dataclass
class LlmPdfResult:
    """LLM 解析結果（アプリ内部形式）"""

    items: list[ParsedItem] = field(default_factory=list)
    settlement_year_month: str | None = None  # 引き落とし年月（YYYY-MM）
    pdf_total_amount: int = 0
    document_type: DocumentType = "card_statement"


# ---------------------------------------------------------------------------
# システムプロンプト
# ---------------------------------------------------------------------------

DEFAULT_SYSTEM_PROMPT = """\
あなたはクレジットカード明細PDFの解析アシスタントです。
アップロードされたPDFからカード利用明細を読み取り、構造化データとして返してください。

## 抽出ルール

1. **明細（items）**: PDFに記載されたすべての利用明細を抽出してください。
   - `transaction_date`: 利用日（YYYY-MM-DD 形式）。年が省略されている場合は引き落とし日や文脈から推定してください。
     - 和暦・2桁年表示の場合（例: 「26 1/16」→ 2026-01-16）は西暦に変換してください。
     - 日付が「年 月日」形式（例: 「26 116」= 2026年1月16日、「26 120」= 2026年1月20日）の場合も正しく解釈してください。
   - `description`: 利用先名称（原文のまま）。値引き・割引情報がある場合はそれも含めてください。
   - `amount`: **請求金額**（円・整数）。値引後の金額がある場合はそちらを使ってください。返品やマイナスがある場合は負の値にしてください。

2. **引き落とし年月（settlement_date）**: 「お引き落とし日」「お支払日」「口座振替日」等として記載された日付の「年月」YYYY-MM形式で返してください。見つからない場合はnullにしてください。

3. **合計請求額（total_amount）**: 「ご請求金額合計」「お支払金額合計」「ご利用合計」等として記載された合計金額を正の整数で返してください。見つからない場合は0にしてください。「ご利用金額合計」と「ご請求金額合計」が別々にある場合は「ご請求金額合計」を優先してください。

## 注意事項
- 年会費やリボ手数料などもitemsに含めてください。
- ポイント充当やキャッシュバックはamountを負にしてください。
- 金額にカンマや全角数字が含まれていても正しく半角数値として返してください。
- ガソリンスタンド等の明細で利用金額と値引後金額が併記されている場合、値引後の金額をamountとしてください。
- 支払方法（１回払い等）や回数はdescriptionに含めないでください。
- 記号（◎、☆等）は無視してください。
"""

# 書類種別の判定指示。
# 管理画面でシステムプロンプトを差し替えても判定が働くよう、プロンプト本体とは別に常に付け足す。
_DOCUMENT_TYPE_INSTRUCTION = """\

## 書類種別（document_type）
アップロードされた書類の種類を判定し、次のいずれかを返してください。
- `card_statement`: クレジットカードの利用明細（複数の利用先・利用日が並ぶ請求書や利用履歴の画面など）
- `receipt`: 店舗で受け取るレシートや領収書（1つの店舗での1回の買い物で、購入した品目と合計金額が並ぶもの）
- `other`: 上記のいずれでもないもの

`receipt` の場合も、読み取れる範囲で items に購入内容を入れてかまいません。
"""

_USER_INSTRUCTION = "このカード明細から利用明細を抽出してください。"


def _build_system_prompt(custom_prompt: str | None) -> str:
    """システムプロンプトに書類種別の判定指示を付け足す。"""
    base = custom_prompt if custom_prompt else DEFAULT_SYSTEM_PROMPT
    return base.rstrip() + "\n" + _DOCUMENT_TYPE_INSTRUCTION


def _convert_to_result(parsed: LlmParsedResult) -> LlmPdfResult:
    """LlmParsedResult をアプリ内部形式に変換する。"""
    items: list[ParsedItem] = []
    for tx in parsed.items:
        try:
            tx_date = date.fromisoformat(tx.transaction_date)
        except ValueError:
            logger.warning("日付のパースに失敗: %s", tx.transaction_date)
            continue
        items.append(ParsedItem(
            transaction_date=tx_date,
            description=tx.description,
            amount=tx.amount,
            default_import=True,
        ))

    settlement_year_month = None
    if parsed.settlement_date:
        # LLM が YYYY-MM 形式で返す。安全のため先頭 7 文字のみ使用
        settlement_year_month = parsed.settlement_date[:7]

    return LlmPdfResult(
        items=items,
        settlement_year_month=settlement_year_month,
        pdf_total_amount=parsed.total_amount,
        document_type=parsed.document_type,
    )


# ---------------------------------------------------------------------------
# メイン関数
# ---------------------------------------------------------------------------


async def parse_pdf_with_llm(
    pdf_bytes: bytes,
    config: LlmConfig,
    model: str = "gpt-4o-mini",
    mime_type: str = "application/pdf",
    custom_prompt: str | None = None,
) -> LlmPdfResult:
    """ファイルバイト列を LLM で解析する（OpenAI Responses API / Vertex AI ネイティブ）。

    PDF の場合はファイルをそのまま、画像（JPEG/PNG 等）の場合は画像として送信する。

    Args:
        pdf_bytes: ファイルの中身（PDF または画像）
        config: LLM 接続情報（resolve_llm_config で解決したもの）
        model: 使用するモデル名
        mime_type: ファイルの MIME タイプ（デフォルト: application/pdf）
        custom_prompt: カスタムシステムプロンプト

    Returns:
        LlmPdfResult: 解析結果
    """
    system_prompt = _build_system_prompt(custom_prompt)

    if config.provider == "vertex":
        part = (
            FilePart(data=pdf_bytes, mime_type=mime_type, filename="card_statement.pdf")
            if mime_type == "application/pdf"
            else ImagePart(data=pdf_bytes, mime_type=mime_type)
        )
        parsed = await vertex_generate_structured(
            config,
            model=model,
            parts=[part, TextPart(text=_USER_INSTRUCTION)],
            schema=LlmParsedResult,
            system_prompt=system_prompt,
        )
        if parsed is None:
            logger.warning("LLM がレスポンスを拒否しました")
            return LlmPdfResult()
        assert isinstance(parsed, LlmParsedResult)
        return _convert_to_result(parsed)

    client = build_openai_client(
        api_key=config.api_key, base_url=config.base_url, api_version=config.api_version
    )

    file_b64 = base64.b64encode(pdf_bytes).decode("utf-8")

    # PDF と画像でコンテンツタイプが異なる
    file_content: Any
    if mime_type == "application/pdf":
        file_content = {
            "type": "input_file",
            "filename": "card_statement.pdf",
            "file_data": f"data:application/pdf;base64,{file_b64}",
        }
    else:
        # JPEG / PNG / GIF / WEBP 等の画像
        file_content = {
            "type": "input_image",
            "image_url": f"data:{mime_type};base64,{file_b64}",
        }

    response = await client.responses.parse(
        model=model,
        input=[
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    file_content,
                    {"type": "input_text", "text": _USER_INSTRUCTION},
                ],
            },
        ],
        text_format=LlmParsedResult,
    )

    parsed = response.output_parsed
    if parsed is None:
        logger.warning("LLM がレスポンスを拒否しました")
        return LlmPdfResult()

    return _convert_to_result(parsed)


# ---------------------------------------------------------------------------
# ストリーミング版
# ---------------------------------------------------------------------------


def _build_client_and_content(
    api_key: str,
    base_url: str | None,
    api_version: str | None,
    mime_type: str,
    pdf_bytes: bytes,
) -> tuple[AsyncOpenAI, Any]:
    """クライアント・ファイルコンテンツを構築する。"""
    client = build_openai_client(api_key=api_key, base_url=base_url, api_version=api_version)

    file_b64 = base64.b64encode(pdf_bytes).decode("utf-8")

    file_content: Any
    if mime_type == "application/pdf":
        file_content = {
            "type": "input_file",
            "filename": "card_statement.pdf",
            "file_data": f"data:application/pdf;base64,{file_b64}",
        }
    else:
        file_content = {
            "type": "input_image",
            "image_url": f"data:{mime_type};base64,{file_b64}",
        }

    return client, file_content


async def stream_parse_pdf_with_llm(
    pdf_bytes: bytes,
    config: LlmConfig,
    model: str = "gpt-4o-mini",
    mime_type: str = "application/pdf",
    custom_prompt: str | None = None,
) -> AsyncGenerator[tuple[str, str | LlmPdfResult], None]:
    """ファイルバイト列を LLM でストリーミング解析する（OpenAI Responses API / Vertex AI ネイティブ）。

    Yields:
        ("delta", text_chunk) — テキストデルタ（JSON の断片）
        ("done", LlmPdfResult) — 解析完了時のアプリ内部形式の結果
    """
    system_prompt = _build_system_prompt(custom_prompt)

    if config.provider == "vertex":
        part = (
            FilePart(data=pdf_bytes, mime_type=mime_type, filename="card_statement.pdf")
            if mime_type == "application/pdf"
            else ImagePart(data=pdf_bytes, mime_type=mime_type)
        )
        async for event_type, data in vertex_stream_structured(
            config,
            model=model,
            parts=[part, TextPart(text=_USER_INSTRUCTION)],
            schema=LlmParsedResult,
            system_prompt=system_prompt,
        ):
            if event_type == "delta":
                yield ("delta", str(data))
            else:
                assert isinstance(data, LlmParsedResult)
                yield ("done", _convert_to_result(data))
        return

    client, file_content = _build_client_and_content(
        config.api_key, config.base_url, config.api_version, mime_type, pdf_bytes,
    )

    async with client.responses.stream(
        model=model,
        input=[
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    file_content,
                    {"type": "input_text", "text": _USER_INSTRUCTION},
                ],
            },
        ],
        text_format=LlmParsedResult,
    ) as stream:
        async for event in stream:
            if event.type == "response.output_text.delta":
                yield ("delta", event.delta)  # type: ignore[union-attr]

        response = await stream.get_final_response()

    parsed = response.output_parsed  # type: ignore[union-attr]
    if parsed is None:
        logger.warning("LLM がレスポンスを拒否しました")
        yield ("done", LlmPdfResult())
        return

    yield ("done", _convert_to_result(parsed))
