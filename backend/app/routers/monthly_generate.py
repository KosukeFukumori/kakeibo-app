"""月次一括生成エンドポイント"""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_account_scope
from app.database import get_db
from app.models import Account, PaymentMethod, SettlementPeriod, Transaction, User
from app.schemas import (CategorySummary, MonthlyGenerateConfirmRequest,
                         MonthlyGenerateConfirmResponse,
                         MonthlyGeneratePreviewItem,
                         MonthlyGeneratePreviewResponse, PaymentMethodSummary)
from app.services.recurring_generation import (load_active_templates,
                                               load_existing_keys,
                                               template_date)
from app.services.settlement_calculator import (
    calculate_date_for_settlement_month, calculate_settlement_month)

router = APIRouter(prefix="/monthly-generate", tags=["monthly-generate"])


def _new_uuid() -> str:
    return str(uuid.uuid4())


def _apply_template(description: str, generation_month: str) -> str:
    """説明文のテンプレート変数を展開する"""
    year, month = int(generation_month[:4]), int(generation_month[5:7])
    prev_m = 12 if month == 1 else month - 1
    next_m = 1 if month == 12 else month + 1
    return (
        description
        .replace("{year}", str(year))
        .replace("{month}", str(month))
        .replace("{prev_month}", str(prev_m))
        .replace("{next_month}", str(next_m))
    )


@router.get("/preview")
async def preview_monthly_generate(
    account_id: str,
    month: str = Query(..., description="YYYY-MM 形式"),
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
) -> MonthlyGeneratePreviewResponse:
    """指定月のプレビューを取得する"""
    _, account = ctx
    templates = await load_active_templates(db, account.id, month)
    existing_set = await load_existing_keys(db, account.id, templates, month)

    items: list[MonthlyGeneratePreviewItem] = []
    for tmpl in templates:
        computed_date = template_date(tmpl, month)
        description = _apply_template(tmpl.description, month)
        already_exists = (tmpl.id, computed_date.isoformat()) in existing_set

        category = (
            CategorySummary(id=tmpl.category.id, name=tmpl.category.name)
            if tmpl.category
            else None
        )
        payment_method = (
            PaymentMethodSummary(
                id=tmpl.payment_method.id,
                name=tmpl.payment_method.name,
                type=tmpl.payment_method.type,
            )
            if tmpl.payment_method
            else None
        )

        items.append(
            MonthlyGeneratePreviewItem(
                recurring_id=tmpl.id,
                description=description,
                transaction_date=computed_date,
                type=tmpl.type,  # type: ignore[arg-type]
                amount=tmpl.amount,
                category_id=tmpl.category_id,
                category=category,
                payment_method_id=tmpl.payment_method_id,
                payment_method=payment_method,
                already_exists=already_exists,
                default_pending=tmpl.default_pending,
            )
        )

    return MonthlyGeneratePreviewResponse(month=month, items=items)


@router.post("/confirm", status_code=status.HTTP_201_CREATED)
async def confirm_monthly_generate(
    account_id: str,
    request: MonthlyGenerateConfirmRequest,
    db: AsyncSession = Depends(get_db),
    ctx: tuple[User, Account] = Depends(require_account_scope("transactions:write")),
) -> MonthlyGenerateConfirmResponse:
    """月次一括生成を確定して取引を登録する"""
    current_user, account = ctx
    created_count = 0

    for item in request.items:
        # 支払い方法を取得（口座スコープ）
        pm: PaymentMethod | None = None
        if item.payment_method_id:
            pm_result = await db.execute(
                select(PaymentMethod).where(
                    and_(
                        PaymentMethod.id == item.payment_method_id,
                        PaymentMethod.account_id == account.id,
                    )
                )
            )
            pm = pm_result.scalar_one_or_none()

        # SettlementPeriod を取得または作成
        settlement_period_id: str | None = None
        if pm and pm.type == "credit_card":
            year_month = calculate_settlement_month(item.transaction_date, pm)
            if year_month:
                sp_result = await db.execute(
                    select(SettlementPeriod).where(
                        and_(
                            SettlementPeriod.account_id == account.id,
                            SettlementPeriod.payment_method_id == pm.id,
                            SettlementPeriod.year_month == year_month,
                        )
                    )
                )
                sp = sp_result.scalar_one_or_none()
                if sp is None:
                    settlement_date = calculate_date_for_settlement_month(year_month, pm)
                    sp = SettlementPeriod(
                        account_id=account.id,
                        payment_method_id=pm.id,
                        year_month=year_month,
                        settlement_date=settlement_date,
                    )
                    db.add(sp)
                    await db.flush()
                settlement_period_id = sp.id

        transaction = Transaction(
            id=_new_uuid(),
            user_id=current_user.id,
            account_id=account.id,
            type=item.type,
            amount=item.amount,
            category_id=item.category_id,
            description=item.description,
            transaction_date=item.transaction_date,
            settlement_period_id=settlement_period_id,
            payment_method_id=item.payment_method_id,
            is_recurring=True,
            recurring_id=item.recurring_id,
            status=item.status,
        )
        db.add(transaction)
        created_count += 1

    await db.flush()
    return MonthlyGenerateConfirmResponse(created_count=created_count)
