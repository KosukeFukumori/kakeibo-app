"""初期データ投入（カテゴリ・支払い方法のシード）"""

import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, AccountUser, Category, PaymentMethod, User

# 初期カテゴリ
INITIAL_CATEGORIES = [
    {"name": "食費", "icon": "🍚", "sort_order": 1},
    {"name": "日用品", "icon": "🛒", "sort_order": 2},
    {"name": "光熱水費", "icon": "💡", "sort_order": 3},
    {"name": "通信費", "icon": "📶", "sort_order": 4},
    {"name": "交通費", "icon": "🚌", "sort_order": 5},
    {"name": "家賃", "icon": "🏠", "sort_order": 6},
    {"name": "医療費", "icon": "🏥", "sort_order": 7},
    {"name": "その他", "icon": "➕", "sort_order": 8},
]

# 初期支払い方法
INITIAL_PAYMENT_METHODS = [
    {
        "name": "現金",
        "type": "cash",
        "closing_day": None,
        "settlement_day": None,
        "settlement_offset_months": None,
        "sort_order": 1,
        "is_active": True,
    },
    {
        "name": "クレジットカード",
        "type": "credit_card",
        "closing_day": None,
        "settlement_day": None,
        "settlement_offset_months": 1,
        "sort_order": 2,
        "is_active": True,
    },
    {
        "name": "デビットカード",
        "type": "debit_card",
        "closing_day": None,
        "settlement_day": None,
        "settlement_offset_months": None,
        "sort_order": 3,
        "is_active": True,
    },
    {
        "name": "口座引落",
        "type": "direct_debit",
        "closing_day": None,
        "settlement_day": None,
        "settlement_offset_months": None,
        "sort_order": 4,
        "is_active": True,
    },
]


async def seed_categories(db: AsyncSession, account_id: str) -> None:
    """カテゴリの初期データを投入する（对象口座に既に存在する場合はスキップ）"""
    result = await db.execute(select(Category).where(Category.account_id == account_id))
    existing = result.scalars().first()
    if existing is not None:
        return

    for data in INITIAL_CATEGORIES:
        category = Category(**data, account_id=account_id)
        db.add(category)

    await db.flush()


async def seed_payment_methods(db: AsyncSession, account_id: str) -> None:
    """支払い方法の初期データを投入する（対象口座に既に存在する場合はスキップ）"""
    result = await db.execute(select(PaymentMethod).where(PaymentMethod.account_id == account_id))
    existing = result.scalars().first()
    if existing is not None:
        return

    for data in INITIAL_PAYMENT_METHODS:
        method = PaymentMethod(**data, account_id=account_id)
        db.add(method)

    await db.flush()


async def seed_admin_user(db: AsyncSession) -> None:
    """環境変数から管理者ユーザーを自動作成する（ユーザーが0人の場合のみ）"""
    from app.auth import hash_password  # 循環インポート回避のためここでインポート

    admin_username = os.getenv("ADMIN_USERNAME")
    admin_password = os.getenv("ADMIN_PASSWORD")

    if not admin_username or not admin_password:
        return

    result = await db.execute(select(User))
    if result.scalars().first() is not None:
        return

    user = User(
        username=admin_username,
        hashed_password=hash_password(admin_password),
        is_admin=True,
    )
    db.add(user)
    await db.flush()

    # デフォルト口座を作成
    account = Account(
        name="メイン口座",
        initial_balance=0,
        sort_order=0,
    )
    db.add(account)
    await db.flush()

    account_user = AccountUser(
        account_id=account.id,
        user_id=user.id,
        role="owner",
    )
    db.add(account_user)
    await db.flush()

    await seed_categories(db, account.id)
    await seed_payment_methods(db, account.id)


async def run_seed(db: AsyncSession) -> None:
    """全シードデータを投入する"""
    await seed_admin_user(db)
