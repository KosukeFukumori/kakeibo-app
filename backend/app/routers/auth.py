"""認証エンドポイント"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import cast

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import CursorResult, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import (
    create_access_token,
    create_refresh_token,
    decode_token,
    delete_refresh_tokens,
    get_current_user,
    get_refresh_token_expire,
    hash_password,
    hash_token,
    verify_password,
)
from app.database import get_db
from app.models import Account, AccountUser, RefreshToken, User
from app.schemas import (
    AuthConfigResponse,
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    OidcCallbackRequest,
    OidcStartResponse,
    RefreshRequest,
    SetupRequest,
    TokenResponse,
    UserResponse,
)
from app.services.ldap_directory import Directory, DirectoryError, get_directory
from app.services.oidc_provider import (
    OidcProvider,
    OidcRejectedError,
    OidcUnavailableError,
    get_oidc_provider,
    new_transaction,
    open_transaction,
    seal_transaction,
)
from app.services.user_admin import AUTH_LDAP

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

LDAP_UNREACHABLE_DETAIL = (
    "LDAP サーバーにつながりません。しばらくしてからやり直してください"
)
LDAP_DISABLED_DETAIL = "LDAP が設定されていないので、このユーザーはログインできません"
LDAP_PASSWORD_DETAIL = "LDAP のユーザーのパスワードは NAS で変えてください"
OIDC_DISABLED_DETAIL = "SSO が設定されていません"
OIDC_UNAVAILABLE_DETAIL = (
    "SSO のサーバーで確かめられません。しばらくしてからやり直すか、パスワードでログインしてください"
)
OIDC_REJECTED_DETAIL = "ログインの有効期限が切れました。もう一度やり直してください"
REFRESH_RACE_DETAIL = "このリフレッシュトークンは別のリクエストで更新済みです"

# ローテーションで失効させてからこの秒数以内に同じトークンが届いたら、盗難ではなくタブ間の競合とみなす
REFRESH_REUSE_GRACE_SECONDS = 60


def _revoked_within_grace(token: RefreshToken, now: datetime) -> bool:
    """トークンが失効してから猶予の秒数以内かどうか（失効時刻が無い古いトークンは対象外）"""
    if token.revoked_at is None:
        return False
    elapsed = now - token.revoked_at.replace(tzinfo=timezone.utc)
    return elapsed <= timedelta(seconds=REFRESH_REUSE_GRACE_SECONDS)


async def _successors_unused(db: AsyncSession, token_id: str) -> bool:
    """このトークンから発行した後継があり、そのどれもまだ使われていないか。

    リフレッシュの応答が端末に届かないと（通信が切れた、タブを閉じた）、端末には失効済みの古いトークンが残る。
    後継が一度も使われていなければ、その再提示は盗難ではなく応答の取りこぼしとみなし、後継をもう1本発行する。
    同じ親を持つ後継は、どれか1本が使われた時点で残りを失効させるので、盗んだ側と正規の端末の両方が使い続けることはできない。
    """
    result = await db.execute(
        select(RefreshToken.is_revoked).where(RefreshToken.parent_id == token_id)
    )
    successors = result.scalars().all()
    return bool(successors) and not any(successors)


@router.post("/setup", status_code=status.HTTP_201_CREATED)
async def setup(
    request: SetupRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    初回セットアップ: 管理者アカウントの作成と初期残高の設定。
    既にユーザーが存在する場合は 409 を返す。
    """
    # 既にユーザーが存在するか確認
    result = await db.execute(select(User))
    existing = result.scalars().first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="セットアップは既に完了しています",
        )

    # 管理者ユーザーを作成
    user = User(
        username=request.username,
        hashed_password=hash_password(request.password),
        is_admin=True,
    )
    db.add(user)
    await db.flush()

    # デフォルト口座を作成
    account = Account(
        name="メイン口座",
        initial_balance=request.initial_balance,
        sort_order=0,
    )
    db.add(account)
    await db.flush()

    # ユーザーを口座に紐付け
    account_user = AccountUser(
        account_id=account.id,
        user_id=user.id,
        role="owner",
    )
    db.add(account_user)
    await db.flush()

    # デフォルトデータを投入
    from app.seed import seed_categories, seed_payment_methods
    await seed_categories(db, account.id)
    await seed_payment_methods(db, account.id)

    return {"message": "セットアップが完了しました", "user_id": user.id}


async def _check_ldap_password(
    directory: Directory | None, username: str, password: str
) -> bool:
    """LDAP サーバーでパスワードを確かめる。確かめられないときは 503（401 にはしない）"""
    if directory is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=LDAP_DISABLED_DETAIL,
        )
    try:
        # ldap3 は同期なので、イベントループを止めないようスレッドで呼ぶ
        return await asyncio.to_thread(directory.check_password, username, password)
    except DirectoryError as e:
        logger.warning("LDAP でパスワードを確かめられませんでした: %s", e)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=LDAP_UNREACHABLE_DETAIL,
        ) from e


async def _find_ldap_user(db: AsyncSession, name: str) -> User | None:
    """LDAP のユーザーを、大文字小文字を区別せずに探す（保存された表記が Taro でも、taro で入れる）"""
    result = await db.execute(
        select(User).where(
            func.lower(User.username) == name.lower(),
            User.auth == AUTH_LDAP,
        )
    )
    return result.scalars().first()


def _issue_tokens(db: AsyncSession, user: User) -> TokenResponse:
    """ログインに成功したユーザーのトークンを発行する"""
    refresh_token_str = create_refresh_token(user.id)
    # リフレッシュトークンは DB には SHA-256 ハッシュのみ保存する
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh_token_str),
            expires_at=get_refresh_token_expire(),
        )
    )
    return TokenResponse(
        access_token=create_access_token(user.id),
        refresh_token=refresh_token_str,
    )


@router.post("/login")
async def login(
    request: LoginRequest,
    db: AsyncSession = Depends(get_db),
    directory: Directory | None = Depends(get_directory),
) -> TokenResponse:
    """ログイン: ユーザー名とパスワードで JWT を発行する。LDAP のユーザーは NAS の LDAP サーバーで照合する"""
    result = await db.execute(select(User).where(User.username == request.username))
    user = result.scalar_one_or_none()
    if user is None:
        user = await _find_ldap_user(db, request.username)

    if user is not None and user.auth == AUTH_LDAP:
        # LDAP のユーザーの hashed_password は空文字で、verify_password に渡すと例外になるので先に分岐する
        password_ok = await _check_ldap_password(
            directory, user.username.lower(), request.password
        )
    else:
        password_ok = user is not None and verify_password(
            request.password, user.hashed_password
        )

    if user is None or not password_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="ユーザー名またはパスワードが正しくありません",
        )

    return _issue_tokens(db, user)


@router.get("/config")
async def auth_config(
    oidc: OidcProvider | None = Depends(get_oidc_provider),
) -> AuthConfigResponse:
    """ログイン画面に出すログイン方法を返す（未ログインで呼べる）"""
    return AuthConfigResponse(oidc_label=oidc.label if oidc is not None else None)


@router.post("/oidc/start")
async def oidc_start(
    oidc: OidcProvider | None = Depends(get_oidc_provider),
) -> OidcStartResponse:
    """SSO でのログインを始める。

    ブラウザは transaction をそのタブに保存してから authorization_url へ移動し、戻ってきたら /oidc/callback に渡す。
    """
    if oidc is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=OIDC_DISABLED_DETAIL
        )
    tx = new_transaction()
    try:
        url = await oidc.authorization_url(tx)
    except OidcUnavailableError as e:
        logger.warning("SSO でのログインを始められませんでした: %s", e)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=OIDC_UNAVAILABLE_DETAIL,
        ) from e
    return OidcStartResponse(authorization_url=url, transaction=seal_transaction(tx))


@router.post("/oidc/callback")
async def oidc_callback(
    request: OidcCallbackRequest,
    db: AsyncSession = Depends(get_db),
    oidc: OidcProvider | None = Depends(get_oidc_provider),
) -> TokenResponse:
    """SSO から戻ってきたブラウザの認可コードを引き換え、JWT を発行する。

    ログインできるのは、LDAP の一覧で許可した人だけ。
    同名でもローカルのユーザーには結び付けない（SSO 側で admin という名前を作られても、このアプリの admin にはなれない）。
    """
    if oidc is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=OIDC_DISABLED_DETAIL
        )
    try:
        tx = open_transaction(request.transaction, request.state)
        username = await oidc.fetch_username(request.code, tx)
    except OidcRejectedError as e:
        logger.warning("SSO でのログインを断りました: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=OIDC_REJECTED_DETAIL
        ) from e
    except OidcUnavailableError as e:
        logger.warning("SSO でのログインを確かめられませんでした: %s", e)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=OIDC_UNAVAILABLE_DETAIL,
        ) from e

    user = await _find_ldap_user(db, username)
    if user is None:
        logger.warning("SSO のユーザー %r は、ログインを許可されていません", username)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"「{username}」は、この家計簿へのログインを許可されていません。管理者に連絡してください",
        )
    return _issue_tokens(db, user)


@router.post("/refresh")
async def refresh(
    request: RefreshRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """リフレッシュトークンで新しいアクセストークンを発行する"""
    # DB のリフレッシュトークンを確認（ハッシュで照合）
    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_token(request.refresh_token)
        )
    )
    stored_token = result.scalar_one_or_none()

    if stored_token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="リフレッシュトークンが無効です",
        )

    now = datetime.now(timezone.utc)

    # 失効済みでも、後継がまだ使われていなければ再発行する（下の _successors_unused を参照）
    reissue = False
    if stored_token.is_revoked:
        if not await _successors_unused(db, stored_token.id):
            if _revoked_within_grace(stored_token, now):
                # 失効の直後に届いたのは、別のタブが同じトークンで先にリフレッシュした競合とみなす。
                # 全失効すると、先にリフレッシュしたタブや他の端末までログアウトさせてしまうので、このリクエストだけを断る。
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=REFRESH_RACE_DETAIL,
                )
            # 再利用検知によるファミリー失効:
            # 後継がすでに使われた（またはログアウトで失効した）トークンが時間をおいて再提示されたら、盗まれて再利用された疑いがある。
            # 同一ユーザーのトークンを失効済みの分も含めて削除し、以降の不正利用を防ぐ。
            # 失効にとどめると、各端末に残った古いトークンが届くたびに再び全失効が起き、端末どうしで交互にログアウトさせ合うので削除する。
            await delete_refresh_tokens(db, stored_token.user_id)
            # get_db は例外送出時にセッションを rollback するため、削除を確実に永続化してから 401 を返す。
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="リフレッシュトークンが無効です",
            )
        reissue = True

    if stored_token.expires_at.replace(tzinfo=timezone.utc) < now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="リフレッシュトークンの有効期限が切れています",
        )

    # JWT のデコードも検証
    payload = decode_token(request.refresh_token)
    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="リフレッシュトークンではありません",
        )

    user_id: str = stored_token.user_id

    if not reissue:
        # 旧トークンを無効化して新しいトークンを発行する。
        # 同じトークンのリフレッシュが同時に届くと、どちらも上の SELECT では未失効に見える。
        # 条件付き UPDATE で失効させ、実際に失効させた側だけがローテーションしたことにする。
        rotated = await db.execute(
            update(RefreshToken)
            .where(RefreshToken.id == stored_token.id, RefreshToken.is_revoked.is_(False))
            .values(is_revoked=True, revoked_at=now)
        )
        if cast(CursorResult, rotated).rowcount == 0:
            # 同時に届いた別のリクエストが先に失効させた。失効済みのトークンが届いたときと同じ扱いにする
            if not await _successors_unused(db, stored_token.id):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=REFRESH_RACE_DETAIL,
                )
        elif stored_token.parent_id is not None:
            # このトークンが使われたので、同じ親から再発行された他のトークンは失効させる。
            # 以後それが提示されたら、後継を持たない失効済みトークンとして再利用検知にかかる。
            await db.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.parent_id == stored_token.parent_id,
                    RefreshToken.id != stored_token.id,
                    RefreshToken.is_revoked.is_(False),
                )
                .values(is_revoked=True, revoked_at=now)
            )

    new_access_token = create_access_token(user_id)
    new_refresh_token_str = create_refresh_token(user_id)

    new_refresh_token = RefreshToken(
        user_id=user_id,
        token_hash=hash_token(new_refresh_token_str),
        expires_at=get_refresh_token_expire(),
        parent_id=stored_token.id,
    )
    db.add(new_refresh_token)

    return TokenResponse(
        access_token=new_access_token,
        refresh_token=new_refresh_token_str,
    )


@router.get("/me", response_model=UserResponse)
async def me(current_user: User = Depends(get_current_user)) -> User:
    """現在のログインユーザー情報を返す"""
    return current_user


@router.put("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    request: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """現在のユーザーのパスワードを変更する（LDAP のユーザーは NAS で変えるので 400）"""
    if current_user.auth == AUTH_LDAP:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=LDAP_PASSWORD_DETAIL,
        )
    if not verify_password(request.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="現在のパスワードが正しくありません",
        )
    current_user.hashed_password = hash_password(request.new_password)

    # パスワード変更後は、盗まれた古いリフレッシュトークンが使い続けられないよう、このユーザーのリフレッシュトークンを全て削除する
    await delete_refresh_tokens(db, current_user.id)


@router.post("/logout")
async def logout(
    request: LogoutRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """ログアウト: リフレッシュトークンを無効化する"""
    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_token(request.refresh_token)
        )
    )
    stored_token = result.scalar_one_or_none()

    if stored_token and not stored_token.is_revoked:
        stored_token.is_revoked = True
        stored_token.revoked_at = datetime.now(timezone.utc)

    return {"message": "ログアウトしました"}
