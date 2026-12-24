"""定期取引テンプレートから月次登録する取引の算出

月次登録のプレビューと、月次登録リマインダーの「登録済み」判定で同じ計算を使うための共通処理。
"""

import calendar
from datetime import date, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import RecurringTransaction, Transaction
from app.services.settlement_calculator import is_non_business_day
from app.utils.date_utils import parse_month, parse_month_range


def compute_transaction_date(
    generation_month: str,
    day_of_month: int,
    offset_months: int,
    adjust_for_holiday: bool = False,
) -> date:
    """生成月・毎月日・オフセット月から取引日を計算する"""
    year, month = int(generation_month[:4]), int(generation_month[5:7])
    total = year * 12 + (month - 1) + offset_months
    new_year, new_month = total // 12, total % 12 + 1
    max_day = calendar.monthrange(new_year, new_month)[1]
    d = date(new_year, new_month, min(day_of_month, max_day))
    if adjust_for_holiday:
        while is_non_business_day(d):
            d += timedelta(days=1)
    return d


def template_date(tmpl: RecurringTransaction, month: str) -> date:
    """テンプレートを指定月に月次登録したときの取引日"""
    return compute_transaction_date(
        month, tmpl.day_of_month, tmpl.offset_months, tmpl.adjust_for_holiday
    )


async def load_active_templates(
    db: AsyncSession, account_id: str, month: str
) -> list[RecurringTransaction]:
    """指定月に月次登録の対象となる有効なテンプレートを取得する（毎月日の昇順）"""
    month_start, month_end = parse_month_range(month)

    result = await db.execute(
        select(RecurringTransaction)
        .options(
            selectinload(RecurringTransaction.category),
            selectinload(RecurringTransaction.payment_method),
        )
        .where(
            and_(
                RecurringTransaction.account_id == account_id,
                RecurringTransaction.is_active.is_(True),
                or_(
                    RecurringTransaction.start_date.is_(None),
                    RecurringTransaction.start_date <= month_end,
                ),
                or_(
                    RecurringTransaction.end_date.is_(None),
                    RecurringTransaction.end_date >= month_start,
                ),
            )
        )
        .order_by(RecurringTransaction.day_of_month)
    )
    return list(result.scalars().all())


async def load_existing_keys(
    db: AsyncSession,
    account_id: str,
    templates: list[RecurringTransaction],
    month: str,
) -> set[tuple[str, str]]:
    """テンプレートから登録済みの取引を (recurring_id, 取引日 ISO 文字列) の集合で返す

    削除済みの取引も含める（月次登録後に消した取引をプレビューで再び未登録扱いにしないため）。
    """
    if not templates:
        return set()
    year, _ = parse_month(month)
    result = await db.execute(
        select(Transaction.recurring_id, Transaction.transaction_date).where(
            and_(
                Transaction.account_id == account_id,
                Transaction.recurring_id.in_([t.id for t in templates]),
                Transaction.transaction_date >= date(year, 1, 1),
                Transaction.transaction_date <= date(year + 2, 12, 31),
            )
        )
    )
    return {(rid, d.isoformat()) for rid, d in result.all() if rid is not None}


async def is_month_generated(db: AsyncSession, account_id: str, month: str) -> bool:
    """口座の指定月について、いずれかのテンプレートの取引がすでに登録されているか

    誰が登録したか（GUI・MCP・どのユーザーか）は問わない。
    月次登録では一部のテンプレートだけを選んで登録することもあるため、1件でもあれば登録済みとみなす。
    """
    templates = await load_active_templates(db, account_id, month)
    existing = await load_existing_keys(db, account_id, templates, month)
    return any((t.id, template_date(t, month).isoformat()) in existing for t in templates)
