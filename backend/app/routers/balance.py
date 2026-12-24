"""残高エンドポイント"""

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_account_scope
from app.database import get_db
from app.models import Account, User
from app.schemas import AnnualUsageItem, BalanceResponse
from app.services.balance_calculator import (
    calculate_annual_usage,
    calculate_balance,
    get_balance_at_month_start,
)
from app.utils.date_utils import parse_month

router = APIRouter(prefix="/balance", tags=["balance"])


@router.get("")
async def get_balance(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
) -> BalanceResponse:
    """口座残高・カード引落待ち金額・引き落とし後の残高を返す"""
    _, account = ctx
    result = await calculate_balance(db, account)
    return BalanceResponse(**result)


@router.get("/at-month-start")
async def get_month_start_balance(
    account_id: str,
    month: str = Query(..., description="YYYY-MM 形式"),
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
) -> dict[str, object]:
    """指定月の月初残高を返す"""
    _, account = ctx
    # 形式・範囲の検証は date_utils に寄せる。
    # 以前はここで独自に解析しており、date() の呼び出しが try の外にあったため 2026-13 のような月が 500 になっていた。
    year, month_num = parse_month(month)
    month_start = date(year, month_num, 1)
    balance = await get_balance_at_month_start(db, account, month_start)
    return {"month": month, "balance": balance}


@router.get("/annual-usage")
async def get_annual_usage(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
) -> list[AnnualUsageItem]:
    """年間利用額集計が有効なカードの利用額を返す"""
    _, account = ctx
    return await calculate_annual_usage(db, account.id)
