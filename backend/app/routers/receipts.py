"""レシート画像・読み取りアイテム管理エンドポイント"""

import io
import logging
import uuid
from pathlib import Path
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, Response
from PIL import Image, ImageOps
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import (
    get_current_admin,
    require_account_jwt_only,
    require_account_scope,
)
from app.database import AsyncSessionLocal, get_db
from app.models import (
    Account,
    AppSettings,
    ReceiptImage,
    ReceiptItem,
    Transaction,
    User,
)
from app.schemas import ReceiptImageResponse, ReceiptQuickScanResponse
from app.services.openai_client import LlmConfig, resolve_llm_config

logger = logging.getLogger(__name__)

# レシート画像の保存先
_RECEIPT_DIR = Path(__file__).parent.parent.parent / "data" / "receipts"

# サムネイルの長辺最大サイズ（px）
_THUMB_MAX_SIDE = 200

# サムネイル再生成タスクの進捗（メモリ上）
_regen_status: dict[str, Any] = {"status": "idle", "done": 0, "total": 0}

_ALLOWED_MIME_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/gif",
    "image/webp",
    "application/pdf",
}
_ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf"}
_PDF_MIME_TYPES = {"application/pdf"}
_IMAGE_MIME_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/gif",
    "image/webp",
}


def _is_pdf(mime_type: str) -> bool:
    return mime_type in _PDF_MIME_TYPES

try:
    from openai import APIError as OpenAIAPIError
except ImportError:  # pragma: no cover
    OpenAIAPIError = Exception  # type: ignore[assignment,misc]

router = APIRouter(prefix="/receipts", tags=["receipts"])
admin_router = APIRouter(prefix="/api/admin/receipts", tags=["receipts-admin"])


def _ensure_receipt_dir() -> Path:
    _RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
    return _RECEIPT_DIR


def _thumb_path(receipt_id: str) -> Path:
    return _ensure_receipt_dir() / f"{receipt_id}_thumb"


def _generate_thumbnail(image_bytes: bytes) -> bytes:
    """画像バイト列を受け取り、長辺 _THUMB_MAX_SIDE px の JPEG サムネイルを返す。

    EXIF の Orientation タグを適用してから縮小するため、スマホ撮影画像も正しい向きになる。
    """
    with Image.open(io.BytesIO(image_bytes)) as img:
        img = ImageOps.exif_transpose(img)  # EXIF 回転・反転を適用
        img = img.convert("RGB")
        img.thumbnail((_THUMB_MAX_SIDE, _THUMB_MAX_SIDE))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        return buf.getvalue()


def _validate_file(file: UploadFile, *, image_only: bool = False) -> str:
    """レシートファイル（画像 or PDF）を検証し、解決済み MIME タイプを返す。

    image_only=True の場合は PDF を拒否する（クイックスキャン用）。
    """
    content_type = file.content_type or ""
    filename = file.filename or ""
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""

    allowed_mimes = _IMAGE_MIME_TYPES if image_only else _ALLOWED_MIME_TYPES
    allowed_exts = (
        {".jpg", ".jpeg", ".png", ".gif", ".webp"}
        if image_only
        else _ALLOWED_EXTENSIONS
    )

    if content_type not in allowed_mimes and ext not in allowed_exts:
        detail = (
            "画像ファイル（JPEG/PNG/GIF/WebP）をアップロードしてください"
            if image_only
            else "画像（JPEG/PNG/GIF/WebP）または PDF をアップロードしてください"
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=detail,
        )

    if content_type in allowed_mimes:
        return content_type

    _ext_to_mime = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".pdf": "application/pdf",
    }
    return _ext_to_mime.get(ext, "image/jpeg")


async def _get_openai_settings(
    db: AsyncSession,
) -> tuple[LlmConfig, str, str | None]:
    """LLM 設定を DB から取得する。(config, model, prompt)"""
    config = await resolve_llm_config(db)
    if config is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="LLM の認証情報が設定されていません。設定画面で設定してください。",
        )

    # レシートOCR 専用設定 → なければ明細解析と同じモデルにフォールバック
    receipt_model_row = await db.get(AppSettings, "receipt_ocr_model")
    if receipt_model_row and receipt_model_row.value:
        model = receipt_model_row.value
    else:
        model_row = await db.get(AppSettings, "openai_model")
        model = model_row.value if model_row and model_row.value else "gpt-4o-mini"

    prompt_row = await db.get(AppSettings, "receipt_ocr_prompt")
    custom_prompt = prompt_row.value if prompt_row and prompt_row.value else None

    return config, model, custom_prompt


async def _get_quick_scan_settings(
    db: AsyncSession,
) -> tuple[LlmConfig, str, str | None]:
    """クイックスキャン用 LLM 設定を取得する。
    モデルの優先順: receipt_scan_model → receipt_ocr_model → openai_model → gpt-4o-mini
    """
    config = await resolve_llm_config(db)
    if config is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="LLM の認証情報が設定されていません。設定画面で設定してください。",
        )

    # クイックスキャン専用 → レシートOCR専用 → 共通モデル の優先順
    scan_model_row = await db.get(AppSettings, "receipt_scan_model")
    if scan_model_row and scan_model_row.value:
        model = scan_model_row.value
    else:
        receipt_model_row = await db.get(AppSettings, "receipt_ocr_model")
        if receipt_model_row and receipt_model_row.value:
            model = receipt_model_row.value
        else:
            model_row = await db.get(AppSettings, "openai_model")
            model = model_row.value if model_row and model_row.value else "gpt-4o-mini"

    # クイックスキャン専用プロンプト → なければ None（デフォルト使用）
    prompt_row = await db.get(AppSettings, "receipt_scan_prompt")
    custom_prompt = prompt_row.value if prompt_row and prompt_row.value else None

    return config, model, custom_prompt


async def _get_openai_settings_standalone(
    db: AsyncSession,
) -> tuple[LlmConfig, str, str | None] | None:
    """_get_openai_settings のバックグラウンド用バリアント。エラー時は None を返す。"""
    config = await resolve_llm_config(db)
    if config is None:
        return None

    receipt_model_row = await db.get(AppSettings, "receipt_ocr_model")
    if receipt_model_row and receipt_model_row.value:
        model = receipt_model_row.value
    else:
        model_row = await db.get(AppSettings, "openai_model")
        model = model_row.value if model_row and model_row.value else "gpt-4o-mini"

    prompt_row = await db.get(AppSettings, "receipt_ocr_prompt")
    custom_prompt = prompt_row.value if prompt_row and prompt_row.value else None

    return config, model, custom_prompt


# ---------------------------------------------------------------------------
# バックグラウンド OCR 処理
# ---------------------------------------------------------------------------


async def _run_ocr_background(receipt_id: str) -> None:
    """バックグラウンドでレシート画像の OCR を実行する。

    独自の DB セッションを使用し、結果を receipt_images / receipt_items に書き込む。
    """
    logger.info("バックグラウンド OCR 開始 (receipt_id=%s)", receipt_id)
    used_model: str | None = None
    async with AsyncSessionLocal() as db:
        try:
            result = await db.execute(
                select(ReceiptImage)
                .options(selectinload(ReceiptImage.items))
                .where(ReceiptImage.id == receipt_id)
            )
            receipt = result.scalar_one_or_none()
            if receipt is None:
                logger.error("レシートが見つかりません (receipt_id=%s)", receipt_id)
                return

            receipt.ocr_status = "processing"
            await db.commit()
            logger.info("OCR processing 開始 (receipt_id=%s)", receipt_id)

            # 画像ファイルを読み込む
            file_path = _ensure_receipt_dir() / receipt.id
            if not file_path.exists():
                receipt.ocr_status = "error"
                receipt.ocr_error = "画像ファイルが見つかりません"
                await db.commit()
                return
            image_bytes = file_path.read_bytes()

            # LLM 設定を取得
            settings = await _get_openai_settings_standalone(db)
            if settings is None:
                receipt.ocr_status = "error"
                receipt.ocr_error = "LLM の認証情報が設定されていません"
                await db.commit()
                return

            llm_config, model, custom_prompt = settings

            # 実行に使用したモデル名を記録
            used_model = model
            receipt.ocr_model = model

            from app.services.receipt_ocr import parse_receipt_image

            ocr_result = await parse_receipt_image(
                image_bytes=image_bytes,
                config=llm_config,
                model=model,
                mime_type=receipt.mime_type,
                custom_prompt=custom_prompt,
            )

            # 既存アイテムを削除（OCR 呼び出し完了後に行い、書き込みロックの保持時間を最小化する）
            for item in receipt.items:
                await db.delete(item)
            await db.flush()

            for i, item in enumerate(ocr_result.items):
                db.add(
                    ReceiptItem(
                        receipt_image_id=receipt.id,
                        name=item.name,
                        quantity=item.quantity,
                        unit_price=item.unit_price,
                        amount=item.amount,
                        sort_order=i,
                    )
                )

            receipt.ocr_status = "done"
            receipt.ocr_error = None
            await db.commit()
            logger.info("OCR 完了 (receipt_id=%s, items=%d)", receipt_id, len(ocr_result.items))

        except Exception as e:
            logger.exception("バックグラウンド OCR に失敗しました (receipt_id=%s)", receipt_id)
            try:
                await db.rollback()
                # エラーステータスを記録
                result2 = await db.execute(
                    select(ReceiptImage).where(ReceiptImage.id == receipt_id)
                )
                receipt2 = result2.scalar_one_or_none()
                if receipt2:
                    receipt2.ocr_status = "error"
                    receipt2.ocr_error = str(e)[:500]
                    if used_model:
                        receipt2.ocr_model = used_model
                    await db.commit()
            except Exception:
                logger.exception("エラーステータスの更新にも失敗しました")


# ---------------------------------------------------------------------------
# エンドポイント
# ---------------------------------------------------------------------------


@router.post(
    "/transactions/{transaction_id}/receipt",
    status_code=status.HTTP_201_CREATED,
)
async def upload_receipt(
    account_id: str,
    transaction_id: str,
    file: UploadFile,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(
        require_account_scope("transactions:write")
    ),
) -> ReceiptImageResponse:
    """レシート画像をアップロードし、OCR をバックグラウンドで実行する。"""
    _, account = ctx

    # 取引の存在確認
    tx_result = await db.execute(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.account_id == account.id,
            Transaction.deleted_at.is_(None),
        )
    )
    tx = tx_result.scalar_one_or_none()
    if tx is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="取引が見つかりません"
        )

    # 既存のレシート画像があれば削除
    existing_result = await db.execute(
        select(ReceiptImage)
        .options(selectinload(ReceiptImage.items))
        .where(ReceiptImage.transaction_id == transaction_id)
    )
    existing = existing_result.scalar_one_or_none()
    if existing:
        old_path = _ensure_receipt_dir() / existing.id
        if old_path.exists():
            old_path.unlink()
        old_thumb = _thumb_path(existing.id)
        if old_thumb.exists():
            old_thumb.unlink()
        await db.delete(existing)
        await db.flush()

    # 画像/PDF バリデーション
    mime_type = _validate_file(file)
    image_bytes = await file.read()
    file_size = len(image_bytes)
    is_pdf = _is_pdf(mime_type)

    # ファイルを保存
    receipt_id = str(uuid.uuid4())
    receipt_dir = _ensure_receipt_dir()
    file_path = receipt_dir / receipt_id
    file_path.write_bytes(image_bytes)

    # サムネイルを生成・保存（PDF は 1 ページ目を変換）
    try:
        if is_pdf:
            from app.services.receipt_ocr import pdf_first_page_jpeg
            first_page = pdf_first_page_jpeg(image_bytes)
            if first_page:
                thumb_bytes = _generate_thumbnail(first_page)
                _thumb_path(receipt_id).write_bytes(thumb_bytes)
        else:
            thumb_bytes = _generate_thumbnail(image_bytes)
            _thumb_path(receipt_id).write_bytes(thumb_bytes)
    except Exception:
        logger.warning("サムネイル生成に失敗しました (receipt_id=%s)", receipt_id)

    # DB にレシート画像を登録（ocr_status=pending）
    receipt_image = ReceiptImage(
        id=receipt_id,
        transaction_id=transaction_id,
        filename=file.filename or ("receipt.pdf" if is_pdf else "receipt.jpg"),
        mime_type=mime_type,
        file_size=file_size,
        ocr_status="pending",
    )
    db.add(receipt_image)
    await db.commit()
    await db.refresh(receipt_image)
    await db.refresh(receipt_image, ["items"])

    # バックグラウンドで OCR を実行
    background_tasks.add_task(_run_ocr_background, receipt_id)

    return ReceiptImageResponse.model_validate(receipt_image)


@router.get("/transactions/{transaction_id}/receipt")
async def get_receipt(
    account_id: str,
    transaction_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(
        require_account_scope("transactions:read")
    ),
) -> ReceiptImageResponse:
    """取引に紐づくレシート画像と読み取りアイテムを取得する。"""
    _, account = ctx

    tx_result = await db.execute(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.account_id == account.id,
            Transaction.deleted_at.is_(None),
        )
    )
    if tx_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="取引が見つかりません"
        )

    result = await db.execute(
        select(ReceiptImage)
        .options(selectinload(ReceiptImage.items))
        .where(ReceiptImage.transaction_id == transaction_id)
    )
    receipt = result.scalar_one_or_none()
    if receipt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="レシート画像が登録されていません",
        )

    return ReceiptImageResponse.model_validate(receipt)


@router.get("/transactions/{transaction_id}/receipt/image")
async def get_receipt_image_file(
    account_id: str,
    transaction_id: str,
    thumbnail: bool = False,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(
        require_account_scope("transactions:read")
    ),
) -> Response:
    """レシート画像ファイルを返す。thumbnail=true の場合はサムネイルを返す（なければフルサイズ）。"""
    _, account = ctx

    tx_result = await db.execute(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.account_id == account.id,
            Transaction.deleted_at.is_(None),
        )
    )
    if tx_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="取引が見つかりません"
        )

    result = await db.execute(
        select(ReceiptImage).where(
            ReceiptImage.transaction_id == transaction_id
        )
    )
    receipt = result.scalar_one_or_none()
    if receipt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="レシート画像が登録されていません",
        )

    receipt_dir = _ensure_receipt_dir()

    if thumbnail:
        thumb = _thumb_path(receipt.id)
        if thumb.exists():
            return Response(content=thumb.read_bytes(), media_type="image/jpeg")

    # フルサイズ（またはサムネイルが存在しない場合のフォールバック）
    file_path = receipt_dir / receipt.id
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="画像ファイルが見つかりません",
        )

    return FileResponse(
        path=str(file_path),
        media_type=receipt.mime_type,
        filename=receipt.filename,
    )


@router.delete(
    "/transactions/{transaction_id}/receipt",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_receipt(
    account_id: str,
    transaction_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(
        require_account_scope("transactions:delete")
    ),
) -> None:
    """レシート画像と読み取りアイテムを削除する。"""
    _, account = ctx

    tx_result = await db.execute(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.account_id == account.id,
            Transaction.deleted_at.is_(None),
        )
    )
    if tx_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="取引が見つかりません"
        )

    result = await db.execute(
        select(ReceiptImage).where(
            ReceiptImage.transaction_id == transaction_id
        )
    )
    receipt = result.scalar_one_or_none()
    if receipt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="レシート画像が登録されていません",
        )

    # ファイルを削除（サムネイルも含む）
    file_path = _ensure_receipt_dir() / receipt.id
    if file_path.exists():
        file_path.unlink()
    thumb = _thumb_path(receipt.id)
    if thumb.exists():
        thumb.unlink()

    await db.delete(receipt)


@router.post("/transactions/{transaction_id}/receipt/reparse")
async def reparse_receipt(
    account_id: str,
    transaction_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(
        require_account_scope("transactions:update")
    ),
) -> ReceiptImageResponse:
    """既存のレシート画像を再度 OCR 解析する（プロンプト変更後の再実行用）。"""
    _, account = ctx

    tx_result = await db.execute(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.account_id == account.id,
            Transaction.deleted_at.is_(None),
        )
    )
    if tx_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="取引が見つかりません"
        )

    result = await db.execute(
        select(ReceiptImage)
        .options(selectinload(ReceiptImage.items))
        .where(ReceiptImage.transaction_id == transaction_id)
    )
    receipt = result.scalar_one_or_none()
    if receipt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="レシート画像が登録されていません",
        )

    if receipt.ocr_status in ("pending", "processing"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="OCR処理が実行中です。完了までお待ちください",
        )

    # ステータスを pending に戻してバックグラウンドで再実行
    receipt.ocr_status = "pending"
    receipt.ocr_error = None
    await db.commit()
    await db.refresh(receipt)
    await db.refresh(receipt, ["items"])

    background_tasks.add_task(_run_ocr_background, receipt.id)

    return ReceiptImageResponse.model_validate(receipt)


# ---------------------------------------------------------------------------
# クイックスキャン（取引登録前・DB保存なし）
# ---------------------------------------------------------------------------


@router.post("/quick-scan")
async def quick_scan_receipt(
    account_id: str,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> ReceiptQuickScanResponse:
    """レシート画像をリアルタイム解析し金額・店名・日付を返す（DB保存なし）。

    取引登録前にレシートをスキャンしてフォームへ自動入力するために使用する。
    DB保存を伴わないプレビュー専用エンドポイントのため、GUI（ログインユーザー）でのみ実行可能とし、APIキー認証は受け付けない。
    """
    from app.services.receipt_ocr import quick_scan_receipt_image

    mime_type = _validate_file(file, image_only=True)
    image_bytes = await file.read()

    llm_config, model, custom_prompt = await _get_quick_scan_settings(db)

    result = await quick_scan_receipt_image(
        image_bytes=image_bytes,
        config=llm_config,
        model=model,
        mime_type=mime_type,
        custom_prompt=custom_prompt,
    )

    return ReceiptQuickScanResponse(
        store_name=result.store_name,
        receipt_date=result.receipt_date,
        total=result.total,
    )


# ---------------------------------------------------------------------------
# レシートアイテム一覧（口座スコープ・全取引横断）
# ---------------------------------------------------------------------------


@router.get("/receipt-items")
async def list_receipt_items(
    account_id: str,
    offset: int = 0,
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(
        require_account_scope("transactions:read")
    ),
) -> list[dict]:
    """口座内の全取引のレシートアイテムを一覧取得する（ページネーション対応）。"""
    _, account = ctx

    # ページネーション対象の transaction_id を取得（JOIN で重複しないよう DISTINCT）
    tx_id_query = (
        select(Transaction.id)
        .distinct()
        .join(ReceiptImage, ReceiptImage.transaction_id == Transaction.id)
        .where(
            Transaction.account_id == account.id,
            Transaction.deleted_at.is_(None),
            Transaction.cancelled_at.is_(None),
        )
        .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
        .offset(offset)
        .limit(limit)
    )
    tx_id_result = await db.execute(tx_id_query)
    tx_ids = [row[0] for row in tx_id_result.all()]

    if not tx_ids:
        return []

    # 対象取引の全アイテムを取得
    query = (
        select(Transaction, ReceiptImage, ReceiptItem)
        .join(ReceiptImage, ReceiptImage.transaction_id == Transaction.id)
        .outerjoin(ReceiptItem, ReceiptItem.receipt_image_id == ReceiptImage.id)
        .where(Transaction.id.in_(tx_ids))
        .order_by(
            Transaction.transaction_date.desc(),
            Transaction.id.desc(),
            ReceiptItem.sort_order,
        )
    )

    result = await db.execute(query)
    rows = result.all()

    # 取引ごとにグループ化（tx_ids の順序を維持）
    grouped: dict[str, dict] = {}
    for tx, receipt_img, item in rows:
        if tx.id not in grouped:
            grouped[tx.id] = {
                "transaction_id": tx.id,
                "transaction_date": tx.transaction_date.isoformat(),
                "description": tx.description,
                "amount": tx.amount,
                "mime_type": receipt_img.mime_type,
                "ocr_status": receipt_img.ocr_status,
                "ocr_error": receipt_img.ocr_error,
                "items": [],
            }
        if item is not None:
            grouped[tx.id]["items"].append({
                "id": item.id,
                "name": item.name,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "amount": item.amount,
            })

    return [grouped[tx_id] for tx_id in tx_ids if tx_id in grouped]


# ---------------------------------------------------------------------------
# レシートアイテム検索（テキスト + ベクター）
# ---------------------------------------------------------------------------


@router.get("/receipt-items/search")
async def search_receipt_items(
    account_id: str,
    q: str = "",
    limit: int = 50,
    use_vector: bool = True,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(
        require_account_scope("transactions:read")
    ),
) -> list[dict]:
    """レシートアイテムを商品名で検索する（テキスト部分一致 + ベクター類似検索）。"""
    from app.routers.transactions.helpers import to_hiragana, to_katakana
    from app.services.embedding_store import (
        generate_embedding,
        search_similar_descriptions,
    )

    _, account = ctx
    q_stripped = q.strip()
    if not q_stripped:
        return []

    matched_names: set[str] = set()

    # 1. テキスト検索（LIKE + ひらがな/カタカナ互換）
    q_hira = to_hiragana(q_stripped)
    q_kata = to_katakana(q_stripped)
    like_conditions = [ReceiptItem.name.ilike(f"%{q_stripped}%")]
    if q_hira != q_stripped:
        like_conditions.append(ReceiptItem.name.ilike(f"%{q_hira}%"))
    if q_kata != q_stripped:
        like_conditions.append(ReceiptItem.name.ilike(f"%{q_kata}%"))

    text_query = (
        select(ReceiptItem.name)
        .distinct()
        .join(ReceiptImage, ReceiptImage.id == ReceiptItem.receipt_image_id)
        .join(Transaction, Transaction.id == ReceiptImage.transaction_id)
        .where(
            Transaction.account_id == account.id,
            Transaction.deleted_at.is_(None),
            or_(*like_conditions),
        )
    )
    text_result = await db.execute(text_query)
    matched_names.update(row[0] for row in text_result.fetchall())

    # 2. ベクター検索（有効かつAPIキーが設定されている場合）
    if use_vector:
        try:
            llm_config = await resolve_llm_config(db)
            settings_result = await db.execute(
                select(AppSettings).where(
                    AppSettings.key.in_(["embedding_model", "desc_search_threshold"])
                )
            )
            settings = {r.key: r.value for r in settings_result.scalars().all() if r.value}

            if llm_config is not None:
                embedding_model = settings.get("embedding_model", "text-embedding-3-small")
                threshold_str = settings.get("desc_search_threshold", "")
                threshold = float(threshold_str) if threshold_str else 0.70

                query_embedding = await generate_embedding(
                    text_input=q_stripped,
                    config=llm_config,
                    model=embedding_model,
                )
                similar = await search_similar_descriptions(
                    db, account.id, query_embedding,
                    limit=20,
                    similarity_threshold=threshold,
                )
                for desc, _dist in similar:
                    matched_names.add(desc)
        except Exception:
            logger.warning("レシートアイテム検索: ベクター検索スキップ", exc_info=True)

    if not matched_names:
        return []

    # 3. マッチした商品名を持つアイテムを取得し、取引ごとにグループ化
    # 商品名の LIKE 条件を再構築（ベクターでマッチした名前も含む）
    name_conditions = [ReceiptItem.name.in_(matched_names)]
    # テキスト検索条件も OR で追加（部分一致でヒットする名前がin_に含まれないケース）
    name_conditions.extend(like_conditions)

    items_query = (
        select(Transaction, ReceiptImage, ReceiptItem)
        .join(ReceiptImage, ReceiptImage.transaction_id == Transaction.id)
        .join(ReceiptItem, ReceiptItem.receipt_image_id == ReceiptImage.id)
        .where(
            Transaction.account_id == account.id,
            Transaction.deleted_at.is_(None),
            or_(*name_conditions),
        )
        .order_by(
            Transaction.transaction_date.desc(),
            Transaction.id.desc(),
            ReceiptItem.sort_order,
        )
        .limit(limit * 10)  # アイテム数ベースの上限
    )
    result = await db.execute(items_query)
    rows = result.all()

    # 取引ごとにグループ化
    grouped: dict[str, dict] = {}
    for tx, receipt_img, item in rows:
        if tx.id not in grouped:
            grouped[tx.id] = {
                "transaction_id": tx.id,
                "transaction_date": tx.transaction_date.isoformat(),
                "description": tx.description,
                "amount": tx.amount,
                "mime_type": receipt_img.mime_type,
                "ocr_status": receipt_img.ocr_status,
                "items": [],
            }
        grouped[tx.id]["items"].append({
            "id": item.id,
            "name": item.name,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "amount": item.amount,
        })

    # limit件に制限
    entries = list(grouped.values())[:limit]
    return entries


# ---------------------------------------------------------------------------
# サムネイル一括再生成
# ---------------------------------------------------------------------------


async def _run_regenerate_thumbnails() -> None:
    """全レシート画像のサムネイルをバックグラウンドで再生成する。"""
    global _regen_status
    logger.info("サムネイル再生成 開始")

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(ReceiptImage))
        receipts = result.scalars().all()

    total = len(receipts)
    _regen_status = {"status": "running", "done": 0, "total": total}

    receipt_dir = _ensure_receipt_dir()
    done = 0
    for receipt in receipts:
        file_path = receipt_dir / receipt.id
        if file_path.exists():
            try:
                raw = file_path.read_bytes()
                if _is_pdf(receipt.mime_type):
                    from app.services.receipt_ocr import pdf_first_page_jpeg
                    first_page = pdf_first_page_jpeg(raw)
                    if first_page:
                        thumb_bytes = _generate_thumbnail(first_page)
                        _thumb_path(receipt.id).write_bytes(thumb_bytes)
                else:
                    thumb_bytes = _generate_thumbnail(raw)
                    _thumb_path(receipt.id).write_bytes(thumb_bytes)
            except Exception:
                logger.warning("サムネイル生成に失敗しました (receipt_id=%s)", receipt.id)
        done += 1
        _regen_status["done"] = done

    _regen_status["status"] = "done"
    logger.info("サムネイル再生成 完了 (%d 件)", total)


@admin_router.post("/regenerate-thumbnails", status_code=status.HTTP_202_ACCEPTED)
async def regenerate_thumbnails(
    background_tasks: BackgroundTasks,
    _: User = Depends(get_current_admin),
) -> dict:
    """全口座のレシート画像サムネイルをバックグラウンドで再生成する（管理者専用）。"""
    if _regen_status["status"] == "running":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="サムネイル再生成は既に実行中です",
        )
    background_tasks.add_task(_run_regenerate_thumbnails)
    return {"status": "accepted"}


@admin_router.get("/regenerate-thumbnails/status")
async def get_regenerate_thumbnails_status(
    _: User = Depends(get_current_admin),
) -> dict:
    """サムネイル再生成の進捗状況を返す（管理者専用）。"""
    return _regen_status


# --- ドキュメントエッジ検出 ---


@router.post("/detect-document-edges")
async def detect_document_edges(
    account_id: str,
    file: UploadFile,
    _ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> dict[str, Any]:
    """画像からドキュメント（レシート）の四隅座標を検出して返す。

    DB保存を伴わないプレビュー専用エンドポイントのため、GUI（ログインユーザー）でのみ実行可能とし、APIキー認証は受け付けない。

    Returns:
        corners: [[x,y], [x,y], [x,y], [x,y]] (topLeft, topRight, bottomRight, bottomLeft)
    """
    from app.services.document_detector import (
        decode_image,
        detect_document_corners,
    )

    content_type = file.content_type or ""
    if not content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="画像ファイルを指定してください")

    image_bytes = await file.read()
    img = decode_image(image_bytes)
    if img is None:
        raise HTTPException(status_code=400, detail="画像のデコードに失敗しました")

    h, w = img.shape[:2]

    try:
        corners = detect_document_corners(img)
        if corners:
            logger.info("ドキュメント検出成功: corners=%s", corners)
            return {"corners": corners}
        logger.info("ドキュメント検出: 四角形が見つかりませんでした")
    except Exception:
        logger.exception("ドキュメントエッジ検出でエラー")

    # デフォルト: 画像全体の5%内側
    return {
        "corners": [
            [round(w * 0.05), round(h * 0.05)],
            [round(w * 0.95), round(h * 0.05)],
            [round(w * 0.95), round(h * 0.95)],
            [round(w * 0.05), round(h * 0.95)],
        ]
    }
