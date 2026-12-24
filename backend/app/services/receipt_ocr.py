"""レシート画像 OCR サービス（OpenAI Vision API）"""

from __future__ import annotations

import base64
import io
import logging
from dataclasses import dataclass, field
from typing import Any

from PIL import Image
from pydantic import BaseModel

from app.services.openai_client import (
    ImagePart,
    InputPart,
    LlmConfig,
    TextPart,
    build_openai_client,
    vertex_generate_structured,
)

logger = logging.getLogger(__name__)

# PDF ページを JPEG 変換するときの DPI
_PDF_DPI = 150


def pdf_to_jpeg_images(pdf_bytes: bytes, dpi: int = _PDF_DPI) -> list[bytes]:
    """PDF バイト列を JPEG 画像バイト列のリストに変換する（1 ページ = 1 要素）。

    poppler-utils (pdftoppm) が必要。
    """
    from pdf2image import convert_from_bytes

    pil_images: list[Image.Image] = convert_from_bytes(pdf_bytes, dpi=dpi)
    result: list[bytes] = []
    for img in pil_images:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=85)
        result.append(buf.getvalue())
    return result


def pdf_first_page_jpeg(pdf_bytes: bytes, dpi: int = 72) -> bytes | None:
    """PDF の 1 ページ目を JPEG バイト列として返す（サムネイル生成用）。失敗時は None。"""
    try:
        pages = pdf_to_jpeg_images(pdf_bytes, dpi=dpi)
        return pages[0] if pages else None
    except Exception:
        logger.warning("PDF の最初のページ変換に失敗しました")
        return None


# ---------------------------------------------------------------------------
# Structured Output 用 Pydantic モデル
# ---------------------------------------------------------------------------


class OcrReceiptItem(BaseModel):
    """LLM が返すレシート明細 1 行"""

    name: str
    quantity: float | None = None
    unit_price: int | None = None
    amount: int


class OcrReceiptResult(BaseModel):
    """LLM が返すレシート解析結果"""

    store_name: str | None = None
    receipt_date: str | None = None  # YYYY-MM-DD
    items: list[OcrReceiptItem]
    total: int = 0


class OcrQuickScanResult(BaseModel):
    """LLM が返すクイックスキャン結果（店名・日付・合計のみ）"""

    store_name: str | None = None
    receipt_date: str | None = None  # YYYY-MM-DD
    total: int = 0


# ---------------------------------------------------------------------------
# アプリ内部形式
# ---------------------------------------------------------------------------


@dataclass
class ParsedReceiptItem:
    """解析した明細 1 件"""

    name: str
    quantity: float | None = None
    unit_price: int | None = None
    amount: int = 0


@dataclass
class ReceiptOcrResult:
    """レシート OCR 解析結果（アプリ内部形式）"""

    store_name: str | None = None
    receipt_date: str | None = None
    items: list[ParsedReceiptItem] = field(default_factory=list)
    total: int = 0


# ---------------------------------------------------------------------------
# デフォルトプロンプト
# ---------------------------------------------------------------------------

DEFAULT_RECEIPT_PROMPT = """\
あなたはレシート画像の読み取りアシスタントです。
アップロードされたレシート写真から情報を読み取り、構造化データとして返してください。

## 抽出ルール

1. **店舗名（store_name）**: レシート上部のロゴや店舗名を読み取ってください。
2. **日付（receipt_date）**: YYYY-MM-DD 形式。和暦の場合は西暦に変換してください。
   - 例: 「R8.3.10」→ 2026-03-10、「令和8年3月10日」→ 2026-03-10
3. **明細（items）**: 各商品の品名・数量・単価・金額を抽出してください。
   - 商品に対して直接の値引きがある場合は、その金額を差し引いた金額を商品価格としてください。
   - 数量はレシートに印字されている数値をそのまま返してください。四捨五入・切り捨て・切り上げは禁止です。
     - 小数で印字されている場合（例: ガソリンの給油量「12.30L」、量り売りの「0.256kg」）は小数のまま返してください。
     - それ以外の個数売りの商品は整数（1, 2, 3 …）で返してください。印字されていない小数を勝手に付け加えないでください。
   - 数量・単価が読み取れない場合は null にしてください。
4. **合計（total）**: 税込の支払金額。

## 注意事項
- 金額（unit_price・amount・total）は全て円単位の整数で返してください。小数を使ってよいのは数量だけです。
- 全角数字は半角に変換してください。
- 読み取れない部分は null にしてください。推測で埋めないでください。
- 軽減税率（8%）対象の※マーク等は無視して構いません。
"""


DEFAULT_RECEIPT_SCAN_PROMPT = """\
あなたはレシート画像の読み取りアシスタントです。
アップロードされたレシート写真から最低限の情報を素早く読み取り、構造化データとして返してください。

## 抽出ルール

1. **店舗名（store_name）**: レシート上部のロゴや店舗名を読み取ってください。
2. **日付（receipt_date）**: YYYY-MM-DD 形式。和暦の場合は西暦に変換してください。
   - 例: 「R8.3.10」→ 2026-03-10、「令和8年3月10日」→ 2026-03-10
3. **合計（total）**: 税込の支払金額。

## 注意事項
- 金額は円単位の整数で返してください。
- 全角数字は半角に変換してください。
- 読み取れない部分は null にしてください。推測で埋めないでください。
- 明細行（個々の商品）の抽出は不要です。
"""


# ---------------------------------------------------------------------------
# メイン関数
# ---------------------------------------------------------------------------


def _receipt_result_from_parsed(parsed: OcrReceiptResult) -> ReceiptOcrResult:
    items = [
        ParsedReceiptItem(
            name=item.name,
            quantity=item.quantity,
            unit_price=item.unit_price,
            amount=item.amount,
        )
        for item in parsed.items
    ]

    return ReceiptOcrResult(
        store_name=parsed.store_name,
        receipt_date=parsed.receipt_date,
        items=items,
        total=parsed.total,
    )


async def parse_receipt_image(
    image_bytes: bytes,
    config: LlmConfig,
    model: str = "gpt-4o-mini",
    mime_type: str = "image/jpeg",
    custom_prompt: str | None = None,
) -> ReceiptOcrResult:
    """レシート画像（または PDF）を LLM で解析する（OpenAI Vision API / Vertex AI ネイティブ）。

    PDF の場合は全ページを JPEG に変換してから送信する。
    """
    # PDF は全ページを JPEG に変換してから画像リストとして扱う
    if mime_type == "application/pdf":
        page_images = pdf_to_jpeg_images(image_bytes)
        if not page_images:
            logger.warning("PDF からページを取得できませんでした")
            return ReceiptOcrResult()
    else:
        page_images = [image_bytes]

    system_prompt = custom_prompt if custom_prompt else DEFAULT_RECEIPT_PROMPT

    if config.provider == "vertex":
        image_mime = "image/jpeg" if mime_type == "application/pdf" else mime_type
        parts: list[InputPart] = [ImagePart(data=b, mime_type=image_mime) for b in page_images]
        parts.append(TextPart(text="このレシート画像の内容を読み取ってください。"))
        parsed = await vertex_generate_structured(
            config,
            model=model,
            parts=parts,
            schema=OcrReceiptResult,
            system_prompt=system_prompt,
        )
        if parsed is None:
            logger.warning("LLM がレスポンスを拒否しました")
            return ReceiptOcrResult()
        assert isinstance(parsed, OcrReceiptResult)
        return _receipt_result_from_parsed(parsed)

    client = build_openai_client(
        api_key=config.api_key, base_url=config.base_url, api_version=config.api_version
    )

    image_content: list[dict[str, Any]] = []
    for b in page_images:
        b64 = base64.b64encode(b).decode("utf-8")
        page_mime = "image/jpeg" if mime_type == "application/pdf" else mime_type
        image_content.append(
            {"type": "input_image", "image_url": f"data:{page_mime};base64,{b64}"}
        )

    input_messages: Any = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": [
                *image_content,
                {"type": "input_text", "text": "このレシート画像の内容を読み取ってください。"},
            ],
        },
    ]

    response = await client.responses.parse(
        model=model,
        input=input_messages,
        text_format=OcrReceiptResult,
    )

    parsed = response.output_parsed
    if parsed is None:
        logger.warning("LLM がレスポンスを拒否しました")
        return ReceiptOcrResult()

    return _receipt_result_from_parsed(parsed)


async def quick_scan_receipt_image(
    image_bytes: bytes,
    config: LlmConfig,
    model: str = "gpt-4o-mini",
    mime_type: str = "image/jpeg",
    custom_prompt: str | None = None,
) -> OcrQuickScanResult:
    """レシート画像から店名・日付・合計だけを素早く取得する（明細不要）。"""
    system_prompt = custom_prompt if custom_prompt else DEFAULT_RECEIPT_SCAN_PROMPT
    user_instruction = "このレシート画像から店舗名・日付・合計金額を読み取ってください。"

    if config.provider == "vertex":
        parsed = await vertex_generate_structured(
            config,
            model=model,
            parts=[ImagePart(data=image_bytes, mime_type=mime_type), TextPart(text=user_instruction)],
            schema=OcrQuickScanResult,
            system_prompt=system_prompt,
        )
        if parsed is None:
            logger.warning("クイックスキャン: LLM がレスポンスを拒否しました")
            return OcrQuickScanResult()
        assert isinstance(parsed, OcrQuickScanResult)
        return parsed

    client = build_openai_client(
        api_key=config.api_key, base_url=config.base_url, api_version=config.api_version
    )

    file_b64 = base64.b64encode(image_bytes).decode("utf-8")

    input_messages: Any = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": [
                {
                    "type": "input_image",
                    "image_url": f"data:{mime_type};base64,{file_b64}",
                },
                {"type": "input_text", "text": user_instruction},
            ],
        },
    ]

    response = await client.responses.parse(
        model=model,
        input=input_messages,
        text_format=OcrQuickScanResult,
    )

    parsed = response.output_parsed
    if parsed is None:
        logger.warning("クイックスキャン: LLM がレスポンスを拒否しました")
        return OcrQuickScanResult()

    return parsed
