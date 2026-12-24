"""月次登録リマインダーの表示判定と非表示設定のエンドポイント（口座単位）

「登録済み」かどうかは口座の取引から判定するため、誰か1人が月次登録すれば口座を共有する全員に対して非表示になる。
「今月は表示しない」はユーザー個人の表示設定として (ユーザー × 口座 × 月) で記録する。
ユーザー個人のGUI表示状態であり外部連携での用途がないため、require_account_jwt_only でAPIキー認証を拒否し、ログインユーザーのみに限定する。
"""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_account_jwt_only
from app.database import get_db
from app.models import Account, RecurringReminderSuppressed, User
from app.services.recurring_generation import is_month_generated
from app.utils.date_utils import parse_month

router = APIRouter(prefix="/recurring-reminder", tags=["recurring-reminder"])


SuppressReason = Literal["dismissed", "registered"]


class ReminderStatusResponse(BaseModel):
    suppressed: bool
    reason: str | None = None


class SuppressRequest(BaseModel):
    month: str  # YYYY-MM 形式
    # migrations/0024_update_recurring_reminder_per_account.sql の CHECK 制約と値をそろえる。
    # str のままだと許容外の値が DB まで届き、IntegrityError が 500 として外に出てしまう。
    reason: SuppressReason


@router.get("/status")
async def get_reminder_status(
    month: str,
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
    db: AsyncSession = Depends(get_db),
) -> ReminderStatusResponse:
    """指定月・口座のリマインダーを表示しなくてよいか確認する

    口座にその月の月次登録済みの取引があれば reason='registered'、ユーザーが非表示にしていれば記録された reason を返す。
    """
    user, account = ctx
    if await is_month_generated(db, account.id, month):
        return ReminderStatusResponse(suppressed=True, reason="registered")
    row = await db.get(RecurringReminderSuppressed, (user.id, account.id, month))
    if row is None:
        return ReminderStatusResponse(suppressed=False)
    return ReminderStatusResponse(suppressed=True, reason=row.reason)


@router.post("/suppress")
async def suppress_reminder(
    body: SuppressRequest,
    ctx: tuple[User, Account] = Depends(require_account_jwt_only()),
    db: AsyncSession = Depends(get_db),
) -> ReminderStatusResponse:
    """指定月・口座のリマインダーを非表示設定にする"""
    user, account = ctx
    parse_month(body.month)
    existing = await db.get(RecurringReminderSuppressed, (user.id, account.id, body.month))
    if existing:
        # 既存行は上書きしないので、保存されている値をそのまま返す。
        # body.reason を返すと、DB に入っていない値をレスポンスに出してしまう。
        return ReminderStatusResponse(suppressed=True, reason=existing.reason)
    db.add(RecurringReminderSuppressed(
        user_id=user.id,
        account_id=account.id,
        month=body.month,
        reason=body.reason,
    ))
    await db.flush()
    return ReminderStatusResponse(suppressed=True, reason=body.reason)
