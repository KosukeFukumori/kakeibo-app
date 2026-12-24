"""ユーザー管理エンドポイント（管理者専用）"""

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import delete_refresh_tokens, get_current_admin, hash_password
from app.database import get_db
from app.models import User
from app.schemas import (
    LdapUserResponse,
    LdapUsersResponse,
    LdapUsersUpdate,
    LocalPasswordRequest,
    UserCreate,
    UserResponse,
    UserUpdate,
)
from app.services.ldap_directory import Directory, DirectoryError, get_directory
from app.services.user_admin import (
    AUTH_LDAP,
    AUTH_LOCAL,
    delete_user_row,
    ensure_local_admin_remains,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=list[UserResponse])
async def list_users(
    _: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> list[User]:
    """ユーザー一覧を返す（管理者のみ）"""
    result = await db.execute(select(User).order_by(User.created_at))
    return list(result.scalars().all())


LDAP_DISABLED_DETAIL = "LDAP が設定されていません"
LDAP_UNREACHABLE_DETAIL = (
    "LDAP サーバーにつながらないため、新しく許可できません。しばらくしてからやり直してください"
)


async def _ldap_response(
    db: AsyncSession, directory: Directory | None
) -> LdapUsersResponse:
    """LDAP のユーザー一覧を組み立てる。

    LDAP サーバーにつながらないときは、許可済みのユーザーだけを error 付きで返す。
    許可後に LDAP から消えた人も、外せるよう許可済みとして一覧に残す。
    """
    if directory is None:
        return LdapUsersResponse(enabled=False, server=None, users=[], error=None)

    rows = (await db.execute(select(User.username, User.auth))).all()
    # 同名かどうかは大文字小文字を区別せずに比べる（LDAP の名前は小文字で扱う）
    allowed = {name.lower() for name, auth in rows if auth == AUTH_LDAP}
    local_names = {name.lower() for name, auth in rows if auth == AUTH_LOCAL}

    display_names: dict[str, str] = {}
    error: str | None = None
    try:
        for u in await asyncio.to_thread(directory.list_users):
            display_names[u.name] = u.display_name
    except DirectoryError as e:
        logger.warning("LDAP のユーザー一覧を取得できませんでした: %s", e)
        error = f"LDAP サーバーにつながりません: {e}"

    users = [
        LdapUserResponse(
            name=name,
            display_name=display_names.get(name) or name,
            allowed=name in allowed,
            local_exists=name in local_names,
        )
        for name in sorted(set(display_names) | allowed)
    ]
    return LdapUsersResponse(
        enabled=True, server=directory.server_label, users=users, error=error
    )


# /{user_id} より先に登録し、ldap という ID のユーザーとして扱われないようにする
@router.get("/ldap", response_model=LdapUsersResponse)
async def list_ldap_users(
    _: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
    directory: Directory | None = Depends(get_directory),
) -> LdapUsersResponse:
    """LDAP サーバーのユーザーと、ログインを許可済みかを返す（管理者のみ）"""
    return await _ldap_response(db, directory)


@router.put("/ldap", response_model=LdapUsersResponse)
async def set_ldap_users(
    request: LdapUsersUpdate,
    current_admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
    directory: Directory | None = Depends(get_directory),
) -> LdapUsersResponse:
    """ログインを許可する LDAP のユーザーを、names の通りにする（管理者のみ）。

    新しく許可した人は一般ユーザーとして追加する。
    同名のローカルユーザーは、id・取引・口座の紐付け・API キーを保ったまま LDAP のユーザーに切り替える。
    許可を外した人は削除する（取引を持つ人は 409）。
    """
    if directory is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=LDAP_DISABLED_DETAIL
        )

    names = {n.strip().lower() for n in request.names if n.strip()}
    ldap_users = (
        (await db.execute(select(User).where(User.auth == AUTH_LDAP))).scalars().all()
    )
    current = {u.username.lower(): u for u in ldap_users}

    # 外す人（自分自身は外せない）
    removed = [u for name, u in current.items() if name not in names]
    if any(u.id == current_admin.id for u in removed):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="自分自身の許可は外せません",
        )

    # 新しく許可する人は、LDAP サーバーにいる名前だけ（外すだけなら LDAP が止まっていても通す）
    added = sorted(names - set(current))
    if added:
        try:
            on_server = {
                u.name for u in await asyncio.to_thread(directory.list_users)
            }
        except DirectoryError as e:
            logger.warning("LDAP のユーザー一覧を取得できませんでした: %s", e)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=LDAP_UNREACHABLE_DETAIL,
            ) from e
        if unknown := [n for n in added if n not in on_server]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"LDAP サーバーにいない名前です: {', '.join(unknown)}",
            )

    for user in removed:
        await delete_user_row(db, user)

    for name in added:
        # 大文字小文字だけが違うユーザー名も同名として扱う
        locals_ = (
            (
                await db.execute(
                    select(User).where(func.lower(User.username) == name)
                )
            )
            .scalars()
            .all()
        )
        if len(locals_) > 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"大文字小文字だけが違う同名のユーザーが複数いるため、「{name}」は許可できません。"
                    "先に不要なユーザーを削除してください"
                ),
            )
        if not locals_:
            db.add(
                User(
                    username=name,
                    hashed_password="",
                    is_admin=False,
                    auth=AUTH_LDAP,
                )
            )
            continue
        local = locals_[0]
        # 同名のローカルユーザーは、データを保ったまま LDAP のユーザーに切り替える
        await ensure_local_admin_remains(db, local)
        local.auth = AUTH_LDAP
        local.hashed_password = ""
        # 失効にとどめると、各端末に残ったトークンが再利用検知を起こし、ログインし直した端末まで巻き込むので削除する
        await delete_refresh_tokens(db, local.id)
        await db.flush()

    await db.flush()
    return await _ldap_response(db, directory)


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    request: UserCreate,
    _: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> User:
    """新しいユーザーを作成する（管理者のみ）"""
    existing = await db.execute(select(User).where(User.username == request.username))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="そのユーザー名は既に使用されています",
        )

    user = User(
        username=request.username,
        hashed_password=hash_password(request.password),
        is_admin=request.is_admin,
    )
    db.add(user)
    await db.flush()
    return user


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: str,
    request: UserUpdate,
    current_admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> User:
    """ユーザーの権限を変更する（管理者のみ・自分自身は変更不可）"""
    if user_id == current_admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="自分自身の権限は変更できません",
        )

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ユーザーが見つかりません",
        )

    if not request.is_admin:
        await ensure_local_admin_remains(db, user)

    user.is_admin = request.is_admin
    await db.flush()
    return user


@router.put("/{user_id}/local-password", response_model=UserResponse)
async def revert_to_local(
    user_id: str,
    request: LocalPasswordRequest,
    _: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> User:
    """LDAP のユーザーを、id とデータを保ったままローカルのユーザーに戻す（管理者のみ）。

    新しいパスワードをこのアプリで持つようになり、NAS のパスワードではログインできなくなる。
    LDAP サーバーには問い合わせないので、LDAP が無効・停止中でも使える。
    ローカルのユーザーには使えない（パスワードの再設定には使わせない）。
    """
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ユーザーが見つかりません",
        )
    if user.auth != AUTH_LDAP:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="LDAP のユーザーではありません",
        )

    user.auth = AUTH_LOCAL
    user.hashed_password = hash_password(request.password)
    # 既存のパスワード変更と同じく、リフレッシュトークンを全て削除する
    await delete_refresh_tokens(db, user.id)
    await db.flush()
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: str,
    current_admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    """ユーザーを削除する（管理者のみ・自分自身は削除不可・取引を持つユーザーは 409）"""
    if user_id == current_admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="自分自身は削除できません",
        )

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ユーザーが見つかりません",
        )

    await delete_user_row(db, user)
