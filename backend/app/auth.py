"""JWT 認証ロジック"""

import hashlib
import logging
import os
import secrets
from collections.abc import Callable, Coroutine
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError
from passlib.context import CryptContext
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import ApiKey, RefreshToken, User

if TYPE_CHECKING:
    pass

# passlib の bcrypt バージョン検出警告を抑制する
logging.getLogger("passlib").setLevel(logging.ERROR)

# 環境変数から取得、なければデフォルト値（本番では必ず変更すること）
SECRET_KEY = os.getenv("SECRET_KEY", "change-this-secret-key-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30
REFRESH_TOKEN_EXPIRE_DAYS = 36500  # 実質無制限（約100年）

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer()

# bcrypt アルゴリズムはパスワードの先頭 72 バイトしか使わない。
BCRYPT_MAX_BYTES = 72


def _truncate_for_bcrypt(password: str) -> bytes:
    """bcrypt に渡すパスワードを UTF-8 の先頭 72 バイトへ切り詰める。

    bcrypt 4.x は 72 バイトを超える入力を黙って切り詰めていたが、5.0.0 からは ValueError を送出するようになった。
    既存ユーザーのハッシュは切り詰められた先頭 72 バイトから作られているため、ハッシュ化と検証の両方で同じ切り詰めを行わないと、長いパスワードのユーザーがログインできなくなる。
    マルチバイト文字の途中で切れた不正な UTF-8 バイト列もそのまま渡す。bcrypt はバイト列として扱うので、4.x が内部で行っていた切り詰めと同じ結果になる。
    """
    return password.encode("utf-8")[:BCRYPT_MAX_BYTES]


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """パスワードを検証する"""
    return pwd_context.verify(_truncate_for_bcrypt(plain_password), hashed_password)


def hash_password(password: str) -> str:
    """パスワードをハッシュ化する"""
    return pwd_context.hash(_truncate_for_bcrypt(password))


def _new_jti() -> str:
    """トークンを一意にするためのランダムな識別子（JWT ID）を返す。

    `exp` は秒単位のため、jti が無いと「同一ユーザーが同じ秒に発行したトークン」がバイト列として完全に一致してしまう。リフレッシュトークンはハッシュに UNIQUE 制約があるため、ログイン直後のリフレッシュや並行リフレッシュが IntegrityError （500）になっていた。
    """
    return secrets.token_urlsafe(16)


def create_access_token(user_id: str) -> str:
    """アクセストークンを生成する（有効期限30分）"""
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": user_id,
        "exp": expire,
        "type": "access",
        "jti": _new_jti(),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def create_refresh_token(user_id: str) -> str:
    """リフレッシュトークンを生成する（有効期限約100年・実質無制限）"""
    expire = datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    payload = {
        "sub": user_id,
        "exp": expire,
        "type": "refresh",
        "jti": _new_jti(),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    """トークンをデコードして payload を返す"""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except PyJWTError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="トークンが無効です",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e


def get_refresh_token_expire() -> datetime:
    """リフレッシュトークンの有効期限を返す"""
    return datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)


def hash_token(token: str) -> str:
    """トークン文字列を SHA-256 でハッシュ化する（DB保存・照合用の共用ヘルパー）"""
    return hashlib.sha256(token.encode()).hexdigest()


async def delete_refresh_tokens(db: AsyncSession, user_id: str) -> None:
    """ユーザーのリフレッシュトークンを失効済みの分も含めてすべて削除する。

    失効（is_revoked）にとどめると、その古いトークンを持つ端末が次にリフレッシュしたときに再利用検知が働き、別の端末でログインし直した直後のトークンまで巻き込んでしまう。
    削除しておけば古いトークンは「無効」として 401 になるだけで、他の端末には影響しない。
    """
    await db.execute(delete(RefreshToken).where(RefreshToken.user_id == user_id))


# ---------------------------------------------------------------------------
# 内部認証ヘルパー
# ---------------------------------------------------------------------------


async def _authenticate_jwt(token: str, db: AsyncSession) -> User:
    """JWTアクセストークンでユーザーを認証する"""
    payload = decode_token(token)

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="アクセストークンではありません",
        )

    user_id: str | None = payload.get("sub")
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="トークンにユーザー情報がありません",
        )

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="ユーザーが見つかりません",
        )

    return user


async def _authenticate_api_key(
    token: str,
    db: AsyncSession,
    required_scope: str | None = None,
    required_account_id: str | None = None,
) -> User:
    """APIキーでユーザーを認証し、必要に応じてスコープと口座を検証する"""
    key_hash = hash_token(token)
    key_result = await db.execute(
        select(ApiKey).where(ApiKey.key_hash == key_hash)
    )
    api_key = key_result.scalar_one_or_none()
    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="APIキーが無効です",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 口座検証（required_account_id が指定された場合のみ）
    if required_account_id is not None and api_key.account_id != required_account_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="このAPIキーはこの口座には使用できません",
        )

    # スコープ検証（required_scope が指定された場合のみ）
    if required_scope is not None:
        scopes = {s.strip() for s in api_key.scopes.split(",") if s.strip()}
        if "*" not in scopes and required_scope not in scopes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"このAPIキーには '{required_scope}' スコープがありません",
            )

    # last_used_at を更新（ベストエフォート）
    await db.execute(
        update(ApiKey)
        .where(ApiKey.id == api_key.id)
        .values(last_used_at=datetime.now(timezone.utc))
    )

    user_result = await db.execute(select(User).where(User.id == api_key.user_id))
    user = user_result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="ユーザーが見つかりません",
        )
    return user


async def get_api_key_scopes(token: str, db: AsyncSession) -> set[str] | None:
    """APIキーのスコープ集合を返す（無効なキーの場合は None）。

    MCPサーバーがツール一覧をキーのスコープに応じて動的に絞り込むために使う、副作用のない参照専用のヘルパー（last_used_at は更新しない）。
    """
    if not token.startswith("kk_"):
        return None
    key_hash = hash_token(token)
    result = await db.execute(select(ApiKey).where(ApiKey.key_hash == key_hash))
    api_key = result.scalar_one_or_none()
    if api_key is None:
        return None
    return {s.strip() for s in api_key.scopes.split(",") if s.strip()}


async def authenticate_api_key_for_mcp(
    token: str,
    db: AsyncSession,
    required_scope: str,
) -> tuple[User, str]:
    """口座IDが未知な文脈（MCPサーバー等）でAPIキーを認証する。

    APIキーは発行時に口座と紐づいているため、URLパスの口座IDに頼らずキー自身から口座を特定できる。(User, account_id) を返す。
    """
    user = await _authenticate_api_key(token, db, required_scope=required_scope)
    key_hash = hash_token(token)
    result = await db.execute(select(ApiKey).where(ApiKey.key_hash == key_hash))
    api_key = result.scalar_one_or_none()
    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="APIキーが無効です",
        )
    return user, api_key.account_id


# ---------------------------------------------------------------------------
# FastAPI 依存関係
# ---------------------------------------------------------------------------


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """現在のユーザーを取得する依存関係（スコープ制限なし）"""
    token = credentials.credentials
    if token.startswith("kk_"):
        return await _authenticate_api_key(token, db)
    return await _authenticate_jwt(token, db)


def require_scope(scope: str) -> Callable[..., Coroutine[Any, Any, User]]:
    """指定スコープを必要とする依存関係ファクトリ。

    - APIキー認証の場合: キーが指定スコープ（または "*"）を持つことを検証する
    - JWT認証の場合: スコープ制限なし（常に通過）
    """
    async def _dep(
        credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
        db: AsyncSession = Depends(get_db),
    ) -> User:
        token = credentials.credentials
        if token.startswith("kk_"):
            return await _authenticate_api_key(token, db, required_scope=scope)
        return await _authenticate_jwt(token, db)

    return _dep


async def get_current_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    """管理者ユーザーを取得する依存関係"""
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="管理者権限が必要です",
        )
    return current_user


async def _get_account_for_user(db: AsyncSession, account_id: str, user_id: str) -> "Any":
    """指定ユーザーがアクセス可能な口座を取得する（存在しない/権限がなければ404）"""
    from app.models import Account, AccountUser  # 循環インポート回避

    result = await db.execute(
        select(Account)
        .join(AccountUser, AccountUser.account_id == Account.id)
        .where(Account.id == account_id, AccountUser.user_id == user_id)
    )
    account = result.scalar_one_or_none()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="口座が見つかりません",
        )
    return account


def require_account_scope(scope: str | None = None):
    """スコープチェック + 口座アクセス権チェックを行う依存関係ファクトリ。

    Returns:
        tuple[User, Account]: 認証済みユーザーとアクセス可能な口座

    返り値の依存関数に `api_key_scope` 属性として scope を持たせる。
    `/api/scopes` エンドポイントがルートの依存関係グラフからこれを読み取り、「APIキーで実際に呼び出せるエンドポイント」一覧を自動生成するために使う（openapi_extra 等での手動タグ付けを不要にし、実装との乖離を防ぐ）。
    """
    async def _check(
        account_id: str,
        credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
        db: AsyncSession = Depends(get_db),
    ) -> "tuple[User, Any]":
        token = credentials.credentials
        if token.startswith("kk_"):
            user = await _authenticate_api_key(token, db, required_scope=scope, required_account_id=account_id)
        else:
            user = await _authenticate_jwt(token, db)

        account = await _get_account_for_user(db, account_id, user.id)
        return user, account

    _check.api_key_scope = scope  # type: ignore[attr-defined]
    return _check


async def require_jwt_only(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """JWT認証のみを受け付ける依存関係（口座に紐づかないエンドポイント用）。

    APIキー認証（`kk_` プレフィックスのトークン）は 403 で拒否する。
    `/api/scopes` など、口座スコープを持たないがログインユーザー限定にしたいエンドポイントに使用する。
    """
    token = credentials.credentials
    if token.startswith("kk_"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="APIキーではこの操作は実行できません。ログインユーザーでの操作が必要です",
        )
    return await _authenticate_jwt(token, db)


def require_account_jwt_only():
    """JWT認証のみを受け付け、口座アクセス権チェックを行う依存関係ファクトリ。

    APIキー認証（`kk_` プレフィックスのトークン）は 403 で拒否する。
    APIキー管理エンドポイントなど、ブラウザのログインユーザーにのみ許可したい操作に使用する（APIキーで自己昇格用のAPIキーを発行できてしまう等を防ぐ）。

    Returns:
        tuple[User, Account]: 認証済みユーザーとアクセス可能な口座
    """
    async def _check(
        account_id: str,
        credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
        db: AsyncSession = Depends(get_db),
    ) -> "tuple[User, Any]":
        token = credentials.credentials
        if token.startswith("kk_"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="APIキーではこの操作は実行できません。ログインユーザーでの操作が必要です",
            )

        user = await _authenticate_jwt(token, db)
        account = await _get_account_for_user(db, account_id, user.id)
        return user, account

    return _check

