"""口座管理エンドポイント"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import get_current_admin, get_current_user
from app.database import get_db
from app.models import Account, AccountUser, User
from app.schemas import (AccountCreate, AccountResponse, AccountUpdate,
                         AccountUserResponse, AddUserToAccountRequest)

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


async def _load_account_with_users(db: AsyncSession, account_id: str) -> Account:
    """ユーザー情報を含む口座を取得する"""
    result = await db.execute(
        select(Account)
        .options(
            selectinload(Account.account_users).selectinload(AccountUser.user)
        )
        .where(Account.id == account_id)
    )
    account = result.scalar_one_or_none()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="口座が見つかりません",
        )
    return account


def _to_response(account: Account) -> AccountResponse:
    """Account モデルを AccountResponse に変換する"""
    users = [
        AccountUserResponse(
            user_id=au.user_id,
            username=au.user.username,
            role=au.role,
        )
        for au in account.account_users
    ]
    return AccountResponse(
        id=account.id,
        name=account.name,
        initial_balance=account.initial_balance,
        sort_order=account.sort_order,
        created_at=account.created_at,
        theme_color=account.theme_color,
        users=users,
    )


@router.get("")
async def list_accounts(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AccountResponse]:
    """現在のユーザーがアクセスできる口座一覧を返す"""
    result = await db.execute(
        select(Account)
        .options(
            selectinload(Account.account_users).selectinload(AccountUser.user)
        )
        .join(AccountUser, AccountUser.account_id == Account.id)
        .where(AccountUser.user_id == current_user.id)
        .order_by(Account.sort_order, Account.created_at)
    )
    accounts = result.scalars().unique().all()
    return [_to_response(a) for a in accounts]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_account(
    request: AccountCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_admin),
) -> AccountResponse:
    """口座を作成する（管理者のみ）"""
    account = Account(
        name=request.name,
        initial_balance=request.initial_balance,
        sort_order=request.sort_order,
        theme_color=request.theme_color,
    )
    db.add(account)
    await db.flush()

    # 作成者を owner として紐付け
    account_user = AccountUser(
        account_id=account.id,
        user_id=current_user.id,
        role="owner",
    )
    db.add(account_user)
    await db.flush()

    # 初期カテゴリ・支払い方法を投入する
    if request.initialize_defaults or request.initialize_payment_methods:
        from app.seed import seed_categories, seed_payment_methods  # 循環インポート回避
        if request.initialize_defaults:
            await seed_categories(db, account.id)
        if request.initialize_payment_methods:
            await seed_payment_methods(db, account.id)

    return _to_response(await _load_account_with_users(db, account.id))


@router.get("/{account_id}")
async def get_account(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AccountResponse:
    """口座の詳細を取得する"""
    # アクセス権チェック
    au_result = await db.execute(
        select(AccountUser).where(
            AccountUser.account_id == account_id,
            AccountUser.user_id == current_user.id,
        )
    )
    if au_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="口座が見つかりません",
        )
    return _to_response(await _load_account_with_users(db, account_id))


@router.put("/{account_id}")
async def update_account(
    account_id: str,
    request: AccountUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AccountResponse:
    """口座情報を更新する（口座メンバーなら誰でも可）"""
    # アクセス権チェック
    au_result = await db.execute(
        select(AccountUser).where(
            AccountUser.account_id == account_id,
            AccountUser.user_id == current_user.id,
        )
    )
    if au_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="口座が見つかりません",
        )

    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="口座が見つかりません",
        )

    update_data = request.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(account, key, value)

    await db.flush()
    return _to_response(await _load_account_with_users(db, account_id))


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_admin),
) -> None:
    """口座を削除する（管理者のみ）"""
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="口座が見つかりません",
        )
    await db.delete(account)


@router.get("/{account_id}/users")
async def list_account_users(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AccountUserResponse]:
    """口座のユーザー一覧を返す"""
    # アクセス権チェック
    au_result = await db.execute(
        select(AccountUser).where(
            AccountUser.account_id == account_id,
            AccountUser.user_id == current_user.id,
        )
    )
    if au_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="口座が見つかりません",
        )

    result = await db.execute(
        select(AccountUser)
        .options(selectinload(AccountUser.user))
        .where(AccountUser.account_id == account_id)
    )
    items = result.scalars().all()
    return [
        AccountUserResponse(
            user_id=au.user_id,
            username=au.user.username,
            role=au.role,
        )
        for au in items
    ]


@router.post("/{account_id}/users", status_code=status.HTTP_201_CREATED)
async def add_user_to_account(
    account_id: str,
    request: AddUserToAccountRequest,
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_admin),
) -> AccountUserResponse:
    """ユーザーを口座に追加する（管理者のみ）"""
    # 口座存在確認
    account_result = await db.execute(select(Account).where(Account.id == account_id))
    if account_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="口座が見つかりません",
        )

    # ユーザー存在確認
    user_result = await db.execute(select(User).where(User.id == request.user_id))
    user = user_result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="ユーザーが見つかりません",
        )

    # 既に紐付いているか確認
    existing = await db.execute(
        select(AccountUser).where(
            AccountUser.account_id == account_id,
            AccountUser.user_id == request.user_id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="このユーザーは既に口座に追加されています",
        )

    account_user = AccountUser(
        account_id=account_id,
        user_id=request.user_id,
        role=request.role,
    )
    db.add(account_user)
    await db.flush()

    return AccountUserResponse(
        user_id=request.user_id,
        username=user.username,
        role=request.role,
    )


@router.delete(
    "/{account_id}/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_user_from_account(
    account_id: str,
    user_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_admin),
) -> None:
    """ユーザーを口座から除外する（管理者のみ）"""
    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="自分自身を口座から削除することはできません",
        )
    result = await db.execute(
        select(AccountUser).where(
            AccountUser.account_id == account_id,
            AccountUser.user_id == user_id,
        )
    )
    account_user = result.scalar_one_or_none()
    if account_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="指定されたユーザーはこの口座に存在しません",
        )
    await db.delete(account_user)
