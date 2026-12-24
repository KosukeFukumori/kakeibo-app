"""支払い方法 CRUD エンドポイント"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_account_scope
from app.database import get_db
from app.models import Account, PaymentMethod, User
from app.schemas import (
    PaymentMethodCreate,
    PaymentMethodReorderRequest,
    PaymentMethodResponse,
    PaymentMethodUpdate,
)

router = APIRouter(prefix="/payment-methods", tags=["payment_methods"])


@router.get("")
async def list_payment_methods(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:read")),
) -> list[PaymentMethodResponse]:
    """支払い方法一覧を取得する"""
    _, account = ctx
    result = await db.execute(
        select(PaymentMethod)
        .where(PaymentMethod.account_id == account.id)
        .order_by(PaymentMethod.sort_order, PaymentMethod.name)
    )
    methods = result.scalars().all()
    return [PaymentMethodResponse.model_validate(m) for m in methods]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_payment_method(
    account_id: str,
    request: PaymentMethodCreate,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:write")),
) -> PaymentMethodResponse:
    """支払い方法を作成する"""
    _, account = ctx
    method = PaymentMethod(
        name=request.name,
        type=request.type,
        closing_day=request.closing_day,
        settlement_day=request.settlement_day,
        settlement_offset_months=request.settlement_offset_months,
        sort_order=request.sort_order,
        is_active=request.is_active,
        adjust_for_holiday=request.adjust_for_holiday,
        annual_usage_tracking=request.annual_usage_tracking,
        annual_usage_start_month=request.annual_usage_start_month,
        annual_usage_start_day=request.annual_usage_start_day,
        account_id=account.id,
    )
    db.add(method)
    await db.flush()
    await db.refresh(method)
    return PaymentMethodResponse.model_validate(method)


@router.put("/{method_id}")
async def update_payment_method(
    account_id: str,
    method_id: str,
    request: PaymentMethodUpdate,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:update")),
) -> PaymentMethodResponse:
    """支払い方法を更新する"""
    _, account = ctx
    result = await db.execute(
        select(PaymentMethod).where(
            and_(PaymentMethod.id == method_id, PaymentMethod.account_id == account.id)
        )
    )
    method = result.scalar_one_or_none()

    if method is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="支払い方法が見つかりません",
        )

    update_data = request.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(method, key, value)

    await db.flush()
    await db.refresh(method)
    return PaymentMethodResponse.model_validate(method)


@router.patch("/reorder", status_code=status.HTTP_204_NO_CONTENT)
async def reorder_payment_methods(
    account_id: str,
    request: PaymentMethodReorderRequest,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:update")),
) -> None:
    """支払い方法の表示順を更新する"""
    _, account = ctx
    for i, method_id in enumerate(request.ordered_ids):
        await db.execute(
            update(PaymentMethod)
            .where(
                and_(
                    PaymentMethod.id == method_id,
                    PaymentMethod.account_id == account.id,
                )
            )
            .values(sort_order=i)
        )


@router.delete("/{method_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_payment_method(
    account_id: str,
    method_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:delete")),
) -> None:
    """支払い方法を削除する"""
    _, account = ctx
    result = await db.execute(
        select(PaymentMethod).where(
            and_(PaymentMethod.id == method_id, PaymentMethod.account_id == account.id)
        )
    )
    method = result.scalar_one_or_none()

    if method is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="支払い方法が見つかりません",
        )

    await db.delete(method)
