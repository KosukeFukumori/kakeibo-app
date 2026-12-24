"""取引 CRUD + 並び替え + 決済期間更新エンドポイント"""

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import require_account_scope
from app.database import get_db
from app.models import (Account, PaymentMethod, SettlementPeriod, Transaction,
                        User)
from app.schemas import (SettlementPeriodResponse, SettlementReorderRequest,
                         TransactionCreate, TransactionReorderRequest,
                         TransactionResponse, TransactionUpdate,
                         UpdateSettlementPeriodRequest)
from app.services.embedding_store import delete_embedding

from .helpers import (delete_settlement_period_if_orphaned,
                      ensure_settlement_periods_not_reconciled,
                      generate_and_store_embedding_bg,
                      get_or_create_settlement_period,
                      load_transaction_with_relations)


def register_crud_routes(router: APIRouter) -> None:
    """CRUD 系ルートを router に登録する"""

    @router.get("/{transaction_id}")
    async def get_transaction(
        account_id: str,
        transaction_id: str,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:read")),
    ) -> TransactionResponse:
        """ID指定で取引を1件取得する"""
        _, account = ctx
        result = await db.execute(
            select(Transaction)
            .options(
                selectinload(Transaction.category),
                selectinload(Transaction.payment_method),
                selectinload(Transaction.settlement_period),
                selectinload(Transaction.receipt_image),
            )
            .where(
                and_(
                    Transaction.id == transaction_id,
                    Transaction.account_id == account.id,
                    Transaction.deleted_at.is_(None),
                )
            )
        )
        t = result.scalar_one_or_none()
        if t is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="取引が見つかりません",
            )
        return TransactionResponse.model_validate(t)

    @router.post("", status_code=status.HTTP_201_CREATED)
    async def create_transaction(
        account_id: str,
        request: TransactionCreate,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:write")),
    ) -> TransactionResponse:
        """取引を作成する。クレジットカードの場合は SettlementPeriod に紐づける"""
        current_user, account = ctx
        settlement_period_id: str | None = None

        if request.payment_method_id and request.type == "expense":
            pm_result = await db.execute(
                select(PaymentMethod).where(
                    and_(
                        PaymentMethod.id == request.payment_method_id,
                        PaymentMethod.account_id == account.id,
                    )
                )
            )
            pm = pm_result.scalar_one_or_none()
            if pm and pm.type == "credit_card":
                sp = await get_or_create_settlement_period(
                    db, account.id, pm, request.transaction_date,
                    override_year_month=request.override_year_month,
                )
                if sp:
                    settlement_period_id = sp.id

        await ensure_settlement_periods_not_reconciled(
            db, [settlement_period_id], request.allow_reconciled,
        )

        transaction = Transaction(
            user_id=current_user.id,
            account_id=account.id,
            type=request.type,
            amount=request.amount,
            point_usage=request.point_usage,
            category_id=request.category_id,
            description=request.description,
            transaction_date=request.transaction_date,
            settlement_period_id=settlement_period_id,
            payment_method_id=request.payment_method_id,
            is_recurring=False,
            status=request.status,
        )
        db.add(transaction)
        await db.flush()

        response = TransactionResponse.model_validate(
            await load_transaction_with_relations(db, transaction.id)
        )

        if transaction.description:
            asyncio.create_task(
                generate_and_store_embedding_bg(
                    transaction.id, account.id, transaction.description
                )
            )

        return response

    @router.put("/{transaction_id}")
    async def update_transaction(
        account_id: str,
        transaction_id: str,
        request: TransactionUpdate,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:update")),
    ) -> TransactionResponse:
        """取引を更新する"""
        _, account = ctx
        result = await db.execute(
            select(Transaction).where(
                and_(
                    Transaction.id == transaction_id,
                    Transaction.account_id == account.id,
                    Transaction.deleted_at.is_(None),
                )
            )
        )
        transaction = result.scalar_one_or_none()

        if transaction is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="取引が見つかりません",
            )

        previous_settlement_period_id = transaction.settlement_period_id

        update_data = request.model_dump(exclude_unset=True)
        override_year_month: str | None = update_data.pop("override_year_month", None)
        allow_reconciled: bool = update_data.pop("allow_reconciled", False)

        if "transaction_date" in update_data or "payment_method_id" in update_data or override_year_month:
            new_date = update_data.get("transaction_date", transaction.transaction_date)
            new_pm_id = update_data.get("payment_method_id", transaction.payment_method_id)

            if new_pm_id:
                pm_result = await db.execute(
                    select(PaymentMethod).where(
                        and_(
                            PaymentMethod.id == new_pm_id,
                            PaymentMethod.account_id == account.id,
                        )
                    )
                )
                pm = pm_result.scalar_one_or_none()
                if pm and pm.type == "credit_card":
                    sp = await get_or_create_settlement_period(
                        db, account.id, pm, new_date,
                        override_year_month=override_year_month,
                    )
                    if sp:
                        update_data["settlement_period_id"] = sp.id
                else:
                    update_data["settlement_period_id"] = None
            else:
                update_data["settlement_period_id"] = None

        # 照合済みの引き落とし月の集計が変わる更新は、明示的な許可がない限り拒否する。
        # キャンセル済みの取引は集計に含まれないため対象外。
        if transaction.cancelled_at is None:
            new_settlement_period_id = update_data.get(
                "settlement_period_id", previous_settlement_period_id
            )
            if new_settlement_period_id != previous_settlement_period_id:
                await ensure_settlement_periods_not_reconciled(
                    db,
                    [previous_settlement_period_id, new_settlement_period_id],
                    allow_reconciled,
                )
            elif any(
                key in update_data and update_data[key] != getattr(transaction, key)
                for key in ("type", "amount", "point_usage", "status")
            ):
                await ensure_settlement_periods_not_reconciled(
                    db, [previous_settlement_period_id], allow_reconciled,
                )

        for key, value in update_data.items():
            setattr(transaction, key, value)

        await db.flush()

        if transaction.settlement_period_id != previous_settlement_period_id:
            await delete_settlement_period_if_orphaned(db, previous_settlement_period_id)

        response = TransactionResponse.model_validate(
            await load_transaction_with_relations(db, transaction_id)
        )

        final_desc = update_data.get("description", transaction.description)
        if final_desc:
            asyncio.create_task(
                generate_and_store_embedding_bg(
                    transaction_id, account.id, final_desc
                )
            )

        return response

    @router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def delete_transaction(
        account_id: str,
        transaction_id: str,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:delete")),
    ) -> None:
        """取引を論理削除する（deleted_at を設定）"""
        _, account = ctx
        result = await db.execute(
            select(Transaction).where(
                and_(
                    Transaction.id == transaction_id,
                    Transaction.account_id == account.id,
                    Transaction.deleted_at.is_(None),
                )
            )
        )
        transaction = result.scalar_one_or_none()

        if transaction is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="取引が見つかりません",
            )

        transaction.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
        await delete_embedding(db, transaction_id)

    @router.post("/{transaction_id}/cancel", status_code=status.HTTP_200_OK)
    async def cancel_transaction(
        account_id: str,
        transaction_id: str,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:update")),
    ) -> TransactionResponse:
        """取引をキャンセルする（一覧には残るが残高計算から除外される）"""
        _, account = ctx
        result = await db.execute(
            select(Transaction).where(
                and_(
                    Transaction.id == transaction_id,
                    Transaction.account_id == account.id,
                    Transaction.deleted_at.is_(None),
                )
            )
        )
        transaction = result.scalar_one_or_none()
        if transaction is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="取引が見つかりません",
            )
        transaction.cancelled_at = datetime.now(timezone.utc).replace(tzinfo=None)
        await db.flush()
        return TransactionResponse.model_validate(
            await load_transaction_with_relations(db, transaction_id)
        )

    @router.post("/{transaction_id}/uncancel", status_code=status.HTTP_200_OK)
    async def uncancel_transaction(
        account_id: str,
        transaction_id: str,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:update")),
    ) -> TransactionResponse:
        """キャンセルされた取引を元に戻す"""
        _, account = ctx
        result = await db.execute(
            select(Transaction).where(
                and_(
                    Transaction.id == transaction_id,
                    Transaction.account_id == account.id,
                    Transaction.deleted_at.is_(None),
                    Transaction.cancelled_at.is_not(None),
                )
            )
        )
        transaction = result.scalar_one_or_none()
        if transaction is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="キャンセル済みの取引が見つかりません",
            )
        transaction.cancelled_at = None
        await db.flush()
        return TransactionResponse.model_validate(
            await load_transaction_with_relations(db, transaction_id)
        )

    @router.post("/{transaction_id}/restore", status_code=status.HTTP_200_OK)
    async def restore_transaction(
        account_id: str,
        transaction_id: str,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:delete")),
    ) -> TransactionResponse:
        """論理削除された取引を復元する"""
        _, account = ctx
        result = await db.execute(
            select(Transaction)
            .options(
                selectinload(Transaction.category),
                selectinload(Transaction.payment_method),
                selectinload(Transaction.settlement_period),
                selectinload(Transaction.receipt_image),
            )
            .where(
                and_(
                    Transaction.id == transaction_id,
                    Transaction.account_id == account.id,
                    Transaction.deleted_at.is_not(None),
                )
            )
        )
        transaction = result.scalar_one_or_none()

        if transaction is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="削除済みの取引が見つかりません",
            )

        transaction.deleted_at = None
        await db.flush()

        if transaction.description:
            asyncio.create_task(
                generate_and_store_embedding_bg(
                    transaction_id, account.id, transaction.description
                )
            )

        return TransactionResponse.model_validate(
            await load_transaction_with_relations(db, transaction_id)
        )

    @router.patch("/reorder", status_code=status.HTTP_204_NO_CONTENT)
    async def reorder_transactions(
        account_id: str,
        request: TransactionReorderRequest,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:update")),
    ) -> None:
        """同一日付内の取引の表示順を更新する"""
        _, account = ctx
        for i, tx_id in enumerate(request.ordered_ids):
            await db.execute(
                text(
                    "UPDATE transactions SET sort_order = :sort_order"
                    " WHERE id = :id AND account_id = :account_id"
                ),
                {"sort_order": i, "id": tx_id, "account_id": account.id},
            )

    @router.patch(
        "/settlement-periods/{settlement_period_id}",
        status_code=status.HTTP_200_OK,
    )
    async def update_settlement_period(
        account_id: str,
        settlement_period_id: str,
        request: UpdateSettlementPeriodRequest,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:update")),
    ) -> SettlementPeriodResponse:
        """引き落とし期間の引き落とし日・照合済みフラグを更新する（部分更新）"""
        _, account = ctx
        result = await db.execute(
            select(SettlementPeriod).where(
                and_(
                    SettlementPeriod.id == settlement_period_id,
                    SettlementPeriod.account_id == account.id,
                )
            )
        )
        sp = result.scalar_one_or_none()
        if sp is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="引き落とし期間が見つかりません",
            )

        if request.settlement_date is not None:
            sp.settlement_date = request.settlement_date
        if request.reconciled is not None:
            sp.reconciled = request.reconciled
            sp.reconciled_at = (
                datetime.now(timezone.utc) if request.reconciled else None
            )

        await db.flush()
        await db.refresh(sp)
        return SettlementPeriodResponse.model_validate(sp)

    @router.patch("/reorder-settlement", status_code=status.HTTP_204_NO_CONTENT)
    async def reorder_settlement_transactions(
        account_id: str,
        request: SettlementReorderRequest,
        db: AsyncSession = Depends(get_db),
        ctx: tuple[User, Account] = Depends(require_account_scope("transactions:update")),
    ) -> None:
        """口座変動ベース表示の同一日付内の表示順を更新する"""
        _, account = ctx
        for item in request.items:
            if item.settlement_period_id:
                # カードグループ: SettlementPeriod.sort_order を更新
                await db.execute(
                    text(
                        "UPDATE settlement_periods SET sort_order = :sort_order"
                        " WHERE id = :id AND account_id = :account_id"
                    ),
                    {
                        "sort_order": item.sort_order,
                        "id": item.settlement_period_id,
                        "account_id": account.id,
                    },
                )
            elif item.transaction_id:
                # 個別取引: Transaction.sort_order を更新
                await db.execute(
                    text(
                        "UPDATE transactions SET sort_order = :sort_order"
                        " WHERE id = :id AND account_id = :account_id"
                    ),
                    {
                        "sort_order": item.sort_order,
                        "id": item.transaction_id,
                        "account_id": account.id,
                    },
                )
