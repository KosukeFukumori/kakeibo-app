"""アプリ設定エンドポイント（管理者専用）"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_admin
from app.database import get_db
from app.models import AppSettings, User

router = APIRouter(prefix="/api/app-settings", tags=["app-settings"])

# 管理対象の設定キー（ホワイトリスト）
_ALLOWED_KEYS = frozenset({
    "llm_provider",
    "openai_api_key",
    "openai_base_url",
    "openai_model",
    "openai_api_version",
    "vertex_project_id",
    "vertex_location",
    "vertex_service_account_json",
    "ai_parse_prompt",
    "embedding_model",
    "embedding_dimensions",
    "suggest_llm_model",
    "suggest_llm_prompt",
    "embedding_similarity_threshold",
    "desc_search_threshold",
    "suggest_enabled",
    "suggest_embedding_enabled",
    "suggest_llm_enabled",
    "receipt_ocr_model",
    "receipt_ocr_prompt",
    "receipt_scan_model",
    "receipt_scan_prompt",
})


class AppSettingItem(BaseModel):
    key: str
    value: str


class AppSettingsResponse(BaseModel):
    items: list[AppSettingItem]


class AppSettingUpdateRequest(BaseModel):
    value: str


@router.get("")
async def get_app_settings(
    _admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> AppSettingsResponse:
    """管理者用：アプリ設定一覧を取得"""
    result = await db.execute(
        select(AppSettings).where(AppSettings.key.in_(_ALLOWED_KEYS))
    )
    rows = result.scalars().all()

    items = []
    for row in rows:
        val = row.value
        # API キー・サービスアカウントJSONは値を返さず、設定済みかどうかだけ伝える
        if row.key in ("openai_api_key", "vertex_service_account_json"):
            val = "__SET__" if val else ""
        items.append(AppSettingItem(key=row.key, value=val))
    return AppSettingsResponse(items=items)


@router.get("/default-prompt")
async def get_default_prompt(
    _admin: User = Depends(get_current_admin),
) -> AppSettingItem:
    """管理者用：AI明細パーサーのデフォルトプロンプトを取得"""
    from app.services.llm_parser import DEFAULT_SYSTEM_PROMPT

    return AppSettingItem(key="ai_parse_prompt", value=DEFAULT_SYSTEM_PROMPT)


@router.get("/default-suggest-prompt")
async def get_default_suggest_prompt(
    _admin: User = Depends(get_current_admin),
) -> AppSettingItem:
    """管理者用：カテゴリサジェスチョン用LLMのデフォルトプロンプトを取得"""
    from app.services.auto_categorize import DEFAULT_SUGGEST_PROMPT

    return AppSettingItem(key="suggest_llm_prompt", value=DEFAULT_SUGGEST_PROMPT)


@router.get("/default-receipt-prompt")
async def get_default_receipt_prompt(
    _admin: User = Depends(get_current_admin),
) -> AppSettingItem:
    """管理者用：レシートOCRのデフォルトプロンプトを取得"""
    from app.services.receipt_ocr import DEFAULT_RECEIPT_PROMPT

    return AppSettingItem(key="receipt_ocr_prompt", value=DEFAULT_RECEIPT_PROMPT)


@router.get("/default-receipt-scan-prompt")
async def get_default_receipt_scan_prompt(
    _admin: User = Depends(get_current_admin),
) -> AppSettingItem:
    """管理者用：レシートスキャン（取引登録前）のデフォルトプロンプトを取得"""
    from app.services.receipt_ocr import DEFAULT_RECEIPT_SCAN_PROMPT

    return AppSettingItem(key="receipt_scan_prompt", value=DEFAULT_RECEIPT_SCAN_PROMPT)


@router.put("/{key}")
async def update_app_setting(
    key: str,
    body: AppSettingUpdateRequest,
    _admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> AppSettingItem:
    """管理者用：アプリ設定を更新（upsert）"""
    if key not in _ALLOWED_KEYS:
        from fastapi import HTTPException, status
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"許可されていない設定キーです: {key}",
        )

    existing = await db.get(AppSettings, key)
    if existing:
        existing.value = body.value
    else:
        db.add(AppSettings(key=key, value=body.value))

    await db.flush()
    return AppSettingItem(key=key, value=body.value)
