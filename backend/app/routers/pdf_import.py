"""カード明細 PDF 取り込みエンドポイント"""

import calendar
import json
import logging
from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_account_jwt_only, require_account_scope
from app.database import get_db
from app.models import Account, AppSettings, PaymentMethod, Transaction, User
from app.routers.transactions.helpers import get_or_create_settlement_period
from app.schemas import (
    PdfDuplicateCandidate,
    PdfDuplicateCheckRequest,
    PdfDuplicateCheckResponse,
    PdfDuplicateCheckResult,
    PdfImportConfirmRequest,
    PdfImportConfirmResponse,
    PdfImportParseResponse,
    PdfParsedItem,
)
from app.services.llm_parser import (
    LlmPdfResult,
    parse_pdf_with_llm,
    stream_parse_pdf_with_llm,
)
from app.services.openai_client import resolve_llm_config

logger = logging.getLogger(__name__)

try:
    from openai import APIError as OpenAIAPIError
except ImportError:  # pragma: no cover
    OpenAIAPIError = Exception  # type: ignore[assignment,misc]

router = APIRouter(prefix="/pdf-import", tags=["pdf-import"])


@router.post("/confirm", status_code=status.HTTP_201_CREATED)
async def confirm_import(
    account_id: str,
    request: PdfImportConfirmRequest,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:write")),
) -> PdfImportConfirmResponse:
    """
    ユーザーが選択した明細を一括登録する。

    map_to_transaction_id が指定されたアイテムはスキップ（重複防止）。
    """
    current_user, account = ctx
    created_count = 0

    for item in request.items:
        # 支払い方法を取得（settlement_date 自動計算のため）
        pm_result = await db.execute(
            select(PaymentMethod).where(
                and_(
                    PaymentMethod.id == item.payment_method_id,
                    PaymentMethod.account_id == account.id,
                )
            )
        )
        pm = pm_result.scalar_one_or_none()
        if pm is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"支払い方法が見つかりません: {item.payment_method_id}",
            )

        settlement_period_id: str | None = None

        # SettlementPeriod を取得または作成（settlement_date の自動算出も含む）
        if pm.type == "credit_card":
            # ユーザー指定の年月があればそちらを優先、なければ取引日から自動算出
            sp = await get_or_create_settlement_period(
                db,
                account.id,
                pm,
                item.transaction_date,
                override_year_month=request.settlement_year_month,
            )
            if sp is not None:
                settlement_period_id = sp.id

        transaction = Transaction(
            user_id=current_user.id,
            account_id=account.id,
            type="expense",
            amount=item.amount,
            category_id=item.category_id,
            description=item.description,
            transaction_date=item.transaction_date,
            settlement_period_id=settlement_period_id,
            payment_method_id=item.payment_method_id,
            is_recurring=False,
            status="confirmed",
        )
        db.add(transaction)
        created_count += 1

    await db.flush()

    return PdfImportConfirmResponse(created_count=created_count)


async def _check_duplicates(
    db: AsyncSession,
    account_id: str,
    payment_method_id: str,
    items: list[PdfParsedItem],
) -> list[PdfParsedItem]:
    """共通の重複チェック処理"""
    result_items: list[PdfParsedItem] = []
    for item in items:
        y, m = item.transaction_date.year, item.transaction_date.month
        date_min = date(y, m, 1)
        date_max = date(y, m, calendar.monthrange(y, m)[1])

        dup_result = await db.execute(
            select(Transaction).where(
                and_(
                    Transaction.account_id == account_id,
                    Transaction.amount == item.amount,
                    Transaction.payment_method_id == payment_method_id,
                    Transaction.transaction_date >= date_min,
                    Transaction.transaction_date <= date_max,
                )
            )
        )
        duplicates = [
            PdfDuplicateCandidate(
                id=t.id,
                transaction_date=t.transaction_date,
                description=t.description,
                amount=t.amount,
            )
            for t in dup_result.scalars().all()
        ]
        result_items.append(PdfParsedItem(
            index=item.index,
            transaction_date=item.transaction_date,
            description=item.description,
            amount=item.amount,
            default_import=item.default_import,
            duplicate_candidates=duplicates,
        ))
    return result_items


@router.post("/check-duplicates")
async def check_duplicates(
    account_id: str,
    request: PdfDuplicateCheckRequest,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> PdfDuplicateCheckResponse:
    """
    カードを解析後に選択した場合など、重複チェックが未実施の明細に対して再チェックする。
    """
    _, account = ctx

    pm_result = await db.execute(
        select(PaymentMethod).where(
            and_(
                PaymentMethod.id == request.payment_method_id,
                PaymentMethod.account_id == account.id,
            )
        )
    )
    if pm_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="支払い方法が見つかりません",
        )

    parsed_items = [
        PdfParsedItem(
            index=item.index,
            transaction_date=item.transaction_date,
            description="",
            amount=item.amount,
            default_import=False,
            duplicate_candidates=[],
        )
        for item in request.items
    ]
    items_with_dups = await _check_duplicates(
        db, account.id, request.payment_method_id, parsed_items
    )

    return PdfDuplicateCheckResponse(
        results=[
            PdfDuplicateCheckResult(
                index=item.index, duplicate_candidates=item.duplicate_candidates
            )
            for item in items_with_dups
        ]
    )


@router.post("/ai-parse")
async def ai_parse_pdf(
    account_id: str,
    file: UploadFile,
    payment_method_id: str = Form(...),
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> PdfImportParseResponse:
    """
    AI（OpenAI）を使ってカード明細 PDF を解析し、明細一覧と重複候補を返す。
    """
    _, account = ctx

    # 許可する MIME タイプ（PDF + 主要画像形式）
    _ALLOWED_MIME_TYPES = {
        "application/pdf",
        "application/octet-stream",
        "image/jpeg",
        "image/jpg",
        "image/png",
        "image/gif",
        "image/webp",
    }
    _ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp"}

    content_type = file.content_type or ""
    filename = file.filename or ""
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if content_type not in _ALLOWED_MIME_TYPES and ext not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="PDF または画像ファイル（JPEG/PNG/GIF/WebP）をアップロードしてください",
        )

    # 実際の MIME タイプを決定（application/octet-stream は拡張子で補完）
    if content_type == "application/octet-stream" or not content_type:
        _ext_to_mime = {
            ".pdf": "application/pdf",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".gif": "image/gif",
            ".webp": "image/webp",
        }
        resolved_mime = _ext_to_mime.get(ext, "application/pdf")
    else:
        resolved_mime = content_type

    # 支払い方法が口座に属するか確認
    pm_result = await db.execute(
        select(PaymentMethod).where(
            and_(
                PaymentMethod.id == payment_method_id,
                PaymentMethod.account_id == account.id,
            )
        )
    )
    if pm_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="支払い方法が見つかりません",
        )

    # LLM 設定を取得
    llm_config = await resolve_llm_config(db)
    if llm_config is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="LLM の認証情報が設定されていません。管理者に設定を依頼してください。",
        )

    model_row = await db.get(AppSettings, "openai_model")
    prompt_row = await db.get(AppSettings, "ai_parse_prompt")
    model = model_row.value if model_row and model_row.value else "gpt-4o-mini"
    custom_prompt = prompt_row.value if prompt_row and prompt_row.value else None

    pdf_bytes = await file.read()

    try:
        llm_result = await parse_pdf_with_llm(
            pdf_bytes=pdf_bytes,
            config=llm_config,
            model=model,
            mime_type=resolved_mime,
            custom_prompt=custom_prompt,
        )
    except OpenAIAPIError as e:
        logger.exception("AI による PDF 解析に失敗しました")
        detail = getattr(e, "message", str(e))
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"OpenAI API エラー: {detail}",
        )
    except Exception:
        logger.exception("AI による PDF 解析に失敗しました")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI による PDF 解析に失敗しました。しばらくしてから再試行してください。",
        )

    # 内部形式 → スキーマ変換
    parsed_items = [
        PdfParsedItem(
            index=i,
            transaction_date=item.transaction_date,
            description=item.description,
            amount=item.amount,
            default_import=item.default_import,
            duplicate_candidates=[],
        )
        for i, item in enumerate(llm_result.items)
    ]

    # 重複チェック
    items_with_dups = await _check_duplicates(
        db, account.id, payment_method_id, parsed_items
    )

    return PdfImportParseResponse(
        items=items_with_dups,
        settlement_year_month=llm_result.settlement_year_month,
        pdf_total_amount=llm_result.pdf_total_amount,
        document_type=llm_result.document_type,
    )


# ---------------------------------------------------------------------------
# SSE ヘルパー
# ---------------------------------------------------------------------------

def _sse_event(event: str, data: dict) -> str:  # noqa: ANN401
    """1 つの SSE メッセージを構築する。"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


# ---------------------------------------------------------------------------
# AI ストリーミング解析
# ---------------------------------------------------------------------------


@router.post("/ai-parse-stream")
async def ai_parse_pdf_stream(
    account_id: str,
    file: UploadFile,
    payment_method_id: str | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> StreamingResponse:
    """AI ストリーミング解析。SSE で中間テキストを送信し、最後に構造化結果を返す。"""
    _, account = ctx

    # --- バリデーション（ai_parse_pdf と共通） ---
    _ALLOWED_MIME_TYPES = {
        "application/pdf",
        "application/octet-stream",
        "image/jpeg",
        "image/jpg",
        "image/png",
        "image/gif",
        "image/webp",
    }
    _ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp"}

    content_type = file.content_type or ""
    filename = file.filename or ""
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if content_type not in _ALLOWED_MIME_TYPES and ext not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="PDF または画像ファイル（JPEG/PNG/GIF/WebP）をアップロードしてください",
        )

    if content_type == "application/octet-stream" or not content_type:
        _ext_to_mime = {
            ".pdf": "application/pdf",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".gif": "image/gif",
            ".webp": "image/webp",
        }
        resolved_mime = _ext_to_mime.get(ext, "application/pdf")
    else:
        resolved_mime = content_type

    # 支払い方法が指定された場合のみ存在確認（未選択のままAI解析する場合はスキップ）
    if payment_method_id:
        pm_result = await db.execute(
            select(PaymentMethod).where(
                and_(
                    PaymentMethod.id == payment_method_id,
                    PaymentMethod.account_id == account.id,
                )
            )
        )
        if pm_result.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="支払い方法が見つかりません",
            )

    llm_config = await resolve_llm_config(db)
    if llm_config is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="LLM の認証情報が設定されていません。管理者に設定を依頼してください。",
        )

    model_row = await db.get(AppSettings, "openai_model")
    prompt_row = await db.get(AppSettings, "ai_parse_prompt")
    model = model_row.value if model_row and model_row.value else "gpt-4o-mini"
    custom_prompt = prompt_row.value if prompt_row and prompt_row.value else None

    pdf_bytes = await file.read()

    async def event_generator():  # noqa: ANN202
        try:
            llm_result: LlmPdfResult | None = None
            async for event_type, data in stream_parse_pdf_with_llm(
                pdf_bytes=pdf_bytes,
                config=llm_config,
                model=model,
                mime_type=resolved_mime,
                custom_prompt=custom_prompt,
            ):
                if event_type == "delta":
                    yield _sse_event("delta", {"text": data})
                elif event_type == "done":
                    llm_result = data  # type: ignore[assignment]

            if llm_result is None:
                yield _sse_event("error", {"detail": "AI による解析結果が空です"})
                return

            # 内部形式 → スキーマ変換
            parsed_items = [
                PdfParsedItem(
                    index=i,
                    transaction_date=item.transaction_date,
                    description=item.description,
                    amount=item.amount,
                    default_import=item.default_import,
                    duplicate_candidates=[],
                )
                for i, item in enumerate(llm_result.items)
            ]

            # 重複チェック（カード未選択時はスキップ）
            items_with_dups = (
                await _check_duplicates(db, account.id, payment_method_id, parsed_items)
                if payment_method_id
                else parsed_items
            )

            response = PdfImportParseResponse(
                items=items_with_dups,
                settlement_year_month=llm_result.settlement_year_month,
                pdf_total_amount=llm_result.pdf_total_amount,
                document_type=llm_result.document_type,
            )
            yield _sse_event("done", response.model_dump(mode="json"))

        except OpenAIAPIError as e:
            logger.exception("AI ストリーミング解析に失敗しました")
            detail = getattr(e, "message", str(e))
            yield _sse_event("error", {"detail": f"OpenAI API エラー: {detail}"})
        except Exception:
            logger.exception("AI ストリーミング解析に失敗しました")
            yield _sse_event("error", {"detail": "AI による PDF 解析に失敗しました。しばらくしてから再試行してください。"})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
