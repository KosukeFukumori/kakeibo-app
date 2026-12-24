"""API キー CRUD エンドポイント"""

import hashlib
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_account_jwt_only
from app.database import get_db
from app.models import Account, ApiKey, User
from app.schemas import (
    ApiKeyCreate,
    ApiKeyCreatedResponse,
    ApiKeyResponse,
    ApiKeyUpdate,
)

router = APIRouter(prefix="/api-keys", tags=["api-keys"])

API_KEY_PREFIX = "kk_"
MAX_KEYS_PER_ACCOUNT = 10
VALID_SCOPES = {
    "*",
    "transactions:read",
    "transactions:write",
    "transactions:update",
    "transactions:delete",
    "settings:read",
    "settings:write",
    "settings:update",
    "settings:delete",
}


def _generate_api_key() -> tuple[str, str]:
    """(平文キー, SHA-256ハッシュ) を返す"""
    raw = secrets.token_hex(32)  # 64文字の16進数
    key = f"{API_KEY_PREFIX}{raw}"
    key_hash = hashlib.sha256(key.encode()).hexdigest()
    return key, key_hash


def _validate_scopes(scopes: list[str]) -> None:
    invalid = set(scopes) - VALID_SCOPES
    if invalid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"無効なスコープが含まれています: {', '.join(sorted(invalid))}。有効値: {', '.join(sorted(VALID_SCOPES))}",
        )
    if not scopes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="スコープを1つ以上指定してください",
        )


@router.get("")
async def list_api_keys(
    db: AsyncSession = Depends(get_db),
    auth: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> list[ApiKeyResponse]:
    """この口座のAPIキー一覧を取得する（平文は含まない）"""
    user, account = auth
    result = await db.execute(
        select(ApiKey)
        .where(ApiKey.user_id == user.id, ApiKey.account_id == account.id)
        .order_by(ApiKey.created_at.desc())
    )
    keys = result.scalars().all()
    return [ApiKeyResponse.model_validate(k) for k in keys]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_api_key(
    request: ApiKeyCreate,
    db: AsyncSession = Depends(get_db),
    auth: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> ApiKeyCreatedResponse:
    """APIキーを新規発行する。平文キーはこのレスポンスにのみ含まれる"""
    user, account = auth

    _validate_scopes(request.scopes)

    # 上限チェック（口座単位）
    count_result = await db.execute(
        select(ApiKey).where(ApiKey.user_id == user.id, ApiKey.account_id == account.id)
    )
    existing = count_result.scalars().all()
    if len(existing) >= MAX_KEYS_PER_ACCOUNT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"1口座あたり最大 {MAX_KEYS_PER_ACCOUNT} 件まで発行できます",
        )

    plaintext_key, key_hash = _generate_api_key()

    api_key = ApiKey(
        user_id=user.id,
        account_id=account.id,
        name=request.name,
        key_hash=key_hash,
        scopes=",".join(request.scopes),
    )
    db.add(api_key)
    # flush ではなく commit する。
    # get_db() の commit は FastAPI がレスポンスを送り切った後に走るため、flush のままだと「発行直後のキーがまだ使えない」時間帯が生まれる。
    await db.commit()

    return ApiKeyCreatedResponse(
        id=api_key.id,
        account_id=account.id,
        name=api_key.name,
        scopes=request.scopes,
        created_at=api_key.created_at,
        last_used_at=None,
        key=plaintext_key,
    )


@router.patch("/{key_id}")
async def update_api_key(
    key_id: str,
    request: ApiKeyUpdate,
    db: AsyncSession = Depends(get_db),
    auth: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> ApiKeyResponse:
    """APIキーの名前・スコープを更新する（平文キー自体は変更されない）"""
    user, account = auth
    result = await db.execute(
        select(ApiKey).where(
            ApiKey.id == key_id,
            ApiKey.user_id == user.id,
            ApiKey.account_id == account.id,
        )
    )
    api_key = result.scalar_one_or_none()
    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="APIキーが見つかりません",
        )

    if request.name is not None:
        api_key.name = request.name
    if request.scopes is not None:
        _validate_scopes(request.scopes)
        api_key.scopes = ",".join(request.scopes)

    # スコープの縮小を即時反映させるため、発行・失効と同様にここで commit する。
    await db.commit()
    return ApiKeyResponse.model_validate(api_key)


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_api_key(
    key_id: str,
    db: AsyncSession = Depends(get_db),
    auth: tuple[User, Account] = Depends(require_account_jwt_only()),
) -> None:
    """APIキーを削除（無効化）する"""
    user, account = auth
    result = await db.execute(
        select(ApiKey).where(
            ApiKey.id == key_id,
            ApiKey.user_id == user.id,
            ApiKey.account_id == account.id,
        )
    )
    api_key = result.scalar_one_or_none()
    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="APIキーが見つかりません",
        )
    await db.delete(api_key)
    # レスポンスを返す前に commit する。
    # get_db() の commit 任せにすると、204 を受け取った直後のリクエストで失効済みキーがまだ通ってしまう。
    await db.commit()
