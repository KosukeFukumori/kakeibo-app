"""カテゴリ CRUD エンドポイント"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_account_scope
from app.database import get_db
from app.models import Account, Category, User
from app.schemas import (
    CategoryCreate,
    CategoryReorderRequest,
    CategoryResponse,
    CategoryUpdate,
)

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("")
async def list_categories(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:read")),
) -> list[CategoryResponse]:
    """カテゴリ一覧を取得する"""
    _, account = ctx
    result = await db.execute(
        select(Category)
        .where(Category.account_id == account.id)
        .order_by(Category.sort_order, Category.name)
    )
    categories = result.scalars().all()
    return [CategoryResponse.model_validate(c) for c in categories]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_category(
    account_id: str,
    request: CategoryCreate,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:write")),
) -> CategoryResponse:
    """カテゴリを作成する"""
    _, account = ctx
    category = Category(
        name=request.name,
        icon=request.icon,
        sort_order=request.sort_order,
        account_id=account.id,
    )
    db.add(category)
    await db.flush()
    await db.refresh(category)
    return CategoryResponse.model_validate(category)


@router.put("/{category_id}")
async def update_category(
    account_id: str,
    category_id: str,
    request: CategoryUpdate,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:update")),
) -> CategoryResponse:
    """カテゴリを更新する"""
    _, account = ctx
    result = await db.execute(
        select(Category).where(
            and_(Category.id == category_id, Category.account_id == account.id)
        )
    )
    category = result.scalar_one_or_none()

    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="カテゴリが見つかりません",
        )

    if request.name is not None:
        category.name = request.name
    if request.icon is not None:
        category.icon = request.icon
    if request.sort_order is not None:
        category.sort_order = request.sort_order

    await db.flush()
    await db.refresh(category)
    return CategoryResponse.model_validate(category)


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    account_id: str,
    category_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:delete")),
) -> None:
    """カテゴリを削除する"""
    _, account = ctx
    result = await db.execute(
        select(Category).where(
            and_(Category.id == category_id, Category.account_id == account.id)
        )
    )
    category = result.scalar_one_or_none()

    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="カテゴリが見つかりません",
        )

    await db.delete(category)


@router.patch("/reorder", status_code=status.HTTP_204_NO_CONTENT)
async def reorder_categories(
    account_id: str,
    request: CategoryReorderRequest,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("settings:update")),
) -> None:
    """カテゴリの表示順を更新する"""
    _, account = ctx
    for i, category_id in enumerate(request.ordered_ids):
        await db.execute(
            update(Category)
            .where(
                and_(Category.id == category_id, Category.account_id == account.id)
            )
            .values(sort_order=i)
        )
