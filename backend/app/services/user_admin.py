"""ユーザーの削除と、ローカルの管理者を最低1人残す決まり。

REST の削除（DELETE /api/users/{user_id}）と LDAP の許可の解除で共通に使う。
"""

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import delete_refresh_tokens
from app.models import (
    RecurringReminderSuppressed,
    RecurringTransaction,
    Transaction,
    User,
)

AUTH_LOCAL = "local"
AUTH_LDAP = "ldap"

LAST_LOCAL_ADMIN_DETAIL = (
    "このアプリのパスワードでログインする管理者が0人になるため実行できません。"
    "LDAP サーバーが止まっても入れるよう、最低1人は残してください"
)


async def ensure_local_admin_remains(db: AsyncSession, user: User) -> None:
    """user が local の管理者でなくなったとき、local の管理者が0人になるなら 400 にする。

    user が local の管理者でなければ何もしない。
    """
    if user.auth != AUTH_LOCAL or not user.is_admin:
        return
    others = await db.scalar(
        select(func.count())
        .select_from(User)
        .where(
            User.auth == AUTH_LOCAL,
            User.is_admin.is_(True),
            User.id != user.id,
        )
    )
    if not others:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=LAST_LOCAL_ADMIN_DETAIL,
        )


async def delete_user_row(db: AsyncSession, user: User) -> None:
    """ユーザーを削除する。

    取引・定期取引は users(id) を参照していて、ユーザーと一緒に消してよいデータではないので、持っているユーザーは 409 で断る。
    リフレッシュトークン・月次リマインダーの非表示設定は一緒に消す（API キー・口座との紐付けは ORM の cascade で消える）。
    """
    await ensure_local_admin_remains(db, user)

    has_transactions = await db.scalar(
        select(Transaction.id).where(Transaction.user_id == user.id).limit(1)
    )
    has_recurring = await db.scalar(
        select(RecurringTransaction.id)
        .where(RecurringTransaction.user_id == user.id)
        .limit(1)
    )
    if has_transactions is not None or has_recurring is not None:
        detail = f"「{user.username}」は取引を登録しているので削除できません"
        if user.auth == AUTH_LDAP:
            detail += "。ローカルのユーザーに戻すことはできます"
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)

    await delete_refresh_tokens(db, user.id)
    await db.execute(
        delete(RecurringReminderSuppressed).where(
            RecurringReminderSuppressed.user_id == user.id
        )
    )
    await db.delete(user)
    await db.flush()
