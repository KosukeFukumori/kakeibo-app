"""定期取引 CRUD エンドポイント"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import require_account_scope
from app.database import get_db
from app.models import Account, RecurringTransaction, User
from app.schemas import (
    RecurringTransactionCreate,
    RecurringTransactionResponse,
    RecurringTransactionUpdate,
)

router = APIRouter(prefix="/recurring", tags=["recurring"])


async def _load_recurring_with_relations(
    db: AsyncSession, recurring_id: str
) -> RecurringTransaction:
    """リレーションを含む定期取引を取得する"""
    result = await db.execute(
        select(RecurringTransaction)
        .options(
            selectinload(RecurringTransaction.category),
            selectinload(RecurringTransaction.payment_method),
        )
        .where(RecurringTransaction.id == recurring_id)
    )
    r = result.scalar_one_or_none()
    if r is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="定期取引が見つかりません",
        )
    return r


@router.get("")
async def list_recurring(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:read")),
) -> list[RecurringTransactionResponse]:
    """定期取引一覧を取得する"""
    _, account = ctx
    result = await db.execute(
        select(RecurringTransaction)
        .options(
            selectinload(RecurringTransaction.category),
            selectinload(RecurringTransaction.payment_method),
        )
        .where(RecurringTransaction.account_id == account.id)
        .order_by(RecurringTransaction.offset_months, RecurringTransaction.day_of_month)
    )
    items = result.scalars().all()
    return [RecurringTransactionResponse.model_validate(r) for r in items]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_recurring(
    account_id: str,
    request: RecurringTransactionCreate,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:write")),
) -> RecurringTransactionResponse:
    """定期取引を作成する"""
    current_user, account = ctx
    recurring = RecurringTransaction(
        user_id=current_user.id,
        account_id=account.id,
        type=request.type,
        amount=request.amount,
        category_id=request.category_id,
        description=request.description,
        payment_method_id=request.payment_method_id,
        day_of_month=request.day_of_month,
        offset_months=request.offset_months,
        default_pending=request.default_pending,
        adjust_for_holiday=request.adjust_for_holiday,
        start_date=request.start_date,
        end_date=request.end_date,
        is_active=request.is_active,
    )
    db.add(recurring)
    await db.flush()

    return RecurringTransactionResponse.model_validate(
        await _load_recurring_with_relations(db, recurring.id)
    )


@router.put("/{recurring_id}")
async def update_recurring(
    account_id: str,
    recurring_id: str,
    request: RecurringTransactionUpdate,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:update")),
) -> RecurringTransactionResponse:
    """定期取引を更新する"""
    _, account = ctx
    result = await db.execute(
        select(RecurringTransaction).where(
            and_(
                RecurringTransaction.id == recurring_id,
                RecurringTransaction.account_id == account.id,
            )
        )
    )
    recurring = result.scalar_one_or_none()

    if recurring is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="定期取引が見つかりません",
        )

    update_data = request.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(recurring, key, value)

    await db.flush()

    return RecurringTransactionResponse.model_validate(
        await _load_recurring_with_relations(db, recurring_id)
    )


@router.delete("/{recurring_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recurring(
    account_id: str,
    recurring_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:delete")),
) -> None:
    """定期取引を削除する"""
    _, account = ctx
    result = await db.execute(
        select(RecurringTransaction).where(
            and_(
                RecurringTransaction.id == recurring_id,
                RecurringTransaction.account_id == account.id,
            )
        )
    )
    recurring = result.scalar_one_or_none()

    if recurring is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="定期取引が見つかりません",
        )

    await db.delete(recurring)
