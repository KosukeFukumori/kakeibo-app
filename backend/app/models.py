"""SQLAlchemy データベースモデル"""

import uuid
from datetime import date, datetime

from sqlalchemy import (Boolean, Date, DateTime, Float, ForeignKey, Index,
                        Integer, String, Text, func)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _new_uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    """ユーザーモデル"""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # パスワードの確認先。local: hashed_password / ldap: NAS の LDAP サーバー（hashed_password は空文字）
    auth: Mapped[str] = mapped_column(
        String(10), default="local", server_default="local", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    # リレーション
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction", back_populates="user"
    )
    recurring_transactions: Mapped[list["RecurringTransaction"]] = relationship(
        "RecurringTransaction", back_populates="user"
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        "RefreshToken", back_populates="user"
    )
    api_keys: Mapped[list["ApiKey"]] = relationship(
        "ApiKey", back_populates="user", cascade="all, delete-orphan"
    )
    account_users: Mapped[list["AccountUser"]] = relationship(
        "AccountUser", back_populates="user", cascade="all, delete-orphan"
    )


class RefreshToken(Base):
    """リフレッシュトークンモデル（無効化管理用）"""

    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # ローテーションやログアウトで失効させた時刻（直後の再提示をタブ間の競合とみなす猶予の判定に使う）
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # ローテーションの元になったトークンの id（ログインで発行したトークンは NULL）。
    # 全失効でまとめて削除するので、外部キー制約は付けない。
    parent_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship("User", back_populates="refresh_tokens")


class Account(Base):
    """口座モデル"""

    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    initial_balance: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    theme_color: Mapped[str] = mapped_column(
        String(20), default="#1a56a0", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    # リレーション
    account_users: Mapped[list["AccountUser"]] = relationship(
        "AccountUser", back_populates="account", cascade="all, delete-orphan"
    )
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction", back_populates="account"
    )
    recurring_transactions: Mapped[list["RecurringTransaction"]] = relationship(
        "RecurringTransaction", back_populates="account"
    )
    categories: Mapped[list["Category"]] = relationship(
        "Category", back_populates="account"
    )
    payment_methods: Mapped[list["PaymentMethod"]] = relationship(
        "PaymentMethod", back_populates="account"
    )
    api_keys: Mapped[list["ApiKey"]] = relationship(
        "ApiKey", back_populates="account", cascade="all, delete-orphan"
    )


class AccountUser(Base):
    """ユーザー⇔口座の紐付けモデル（多対多中間テーブル）"""

    __tablename__ = "account_users"

    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(
        String(20), default="member", nullable=False
    )  # owner, member

    # リレーション
    account: Mapped["Account"] = relationship("Account", back_populates="account_users")
    user: Mapped["User"] = relationship("User", back_populates="account_users")


class Category(Base):
    """カテゴリモデル"""

    __tablename__ = "categories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("accounts.id"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    icon: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # リレーション
    account: Mapped["Account | None"] = relationship("Account", back_populates="categories")
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction", back_populates="category"
    )
    recurring_transactions: Mapped[list["RecurringTransaction"]] = relationship(
        "RecurringTransaction", back_populates="category"
    )


class PaymentMethod(Base):
    """支払い方法モデル"""

    __tablename__ = "payment_methods"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("accounts.id"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    type: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # cash, credit_card, debit_card, bank_transfer, direct_debit, prepaid
    closing_day: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )  # 締め日（credit_card用）
    settlement_day: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )  # 引き落とし日（credit_card用）
    settlement_offset_months: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )  # 月数オフセット
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    adjust_for_holiday: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )  # 土日祝の場合は翌営業日に調整（credit_card用）
    annual_usage_tracking: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )  # 年間利用額集計を有効にする
    annual_usage_start_month: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )  # 集計開始月（1〜12）
    annual_usage_start_day: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )  # 集計開始日（1〜31）

    # リレーション
    account: Mapped["Account | None"] = relationship("Account", back_populates="payment_methods")
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction", back_populates="payment_method"
    )
    recurring_transactions: Mapped[list["RecurringTransaction"]] = relationship(
        "RecurringTransaction", back_populates="payment_method"
    )
    settlement_periods: Mapped[list["SettlementPeriod"]] = relationship(
        "SettlementPeriod", back_populates="payment_method"
    )


class SettlementPeriod(Base):
    """引き落とし期間モデル（カード×月ごとに1レコード）"""

    __tablename__ = "settlement_periods"
    __table_args__ = (
        Index(
            "ix_settlement_periods_unique",
            "account_id",
            "payment_method_id",
            "year_month",
            unique=True,
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("accounts.id"), nullable=False
    )
    payment_method_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("payment_methods.id"), nullable=False
    )
    year_month: Mapped[str] = mapped_column(
        String(7), nullable=False
    )  # "YYYY-MM" 引き落とし月
    settlement_date: Mapped[date | None] = mapped_column(
        Date, nullable=True
    )  # 実際の引き落とし日（自動算出 or 手動設定）
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reconciled: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )  # 明細書と突き合わせて照合済みか
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # リレーション
    account: Mapped["Account"] = relationship("Account")
    payment_method: Mapped["PaymentMethod"] = relationship(
        "PaymentMethod", back_populates="settlement_periods"
    )
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction", back_populates="settlement_period"
    )


class Transaction(Base):
    """取引モデル"""

    __tablename__ = "transactions"
    __table_args__ = (
        Index("ix_transactions_transaction_date", "transaction_date"),
        # 月別一覧取得（account_id + transaction_date）で使用
        Index("ix_transactions_account_date", "account_id", "transaction_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False
    )
    account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("accounts.id"), nullable=True
    )
    type: Mapped[str] = mapped_column(
        String(10), nullable=False
    )  # income, expense
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    category_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("categories.id"), nullable=True
    )
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    settlement_period_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("settlement_periods.id"), nullable=True
    )  # SettlementPeriod への FK
    payment_method_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("payment_methods.id"), nullable=True
    )
    is_recurring: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recurring_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("recurring_transactions.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default="confirmed", nullable=False
    )  # confirmed, pending
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    point_usage: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # リレーション
    user: Mapped["User"] = relationship("User", back_populates="transactions")
    account: Mapped["Account | None"] = relationship("Account", back_populates="transactions")
    category: Mapped["Category | None"] = relationship(
        "Category", back_populates="transactions"
    )
    payment_method: Mapped["PaymentMethod | None"] = relationship(
        "PaymentMethod", back_populates="transactions"
    )
    settlement_period: Mapped["SettlementPeriod | None"] = relationship(
        "SettlementPeriod", back_populates="transactions"
    )
    recurring_transaction: Mapped["RecurringTransaction | None"] = relationship(
        "RecurringTransaction", back_populates="transactions"
    )
    receipt_image: Mapped["ReceiptImage | None"] = relationship(
        "ReceiptImage", back_populates="transaction", uselist=False, cascade="all, delete-orphan"
    )


class RecurringTransaction(Base):
    """定期取引テンプレートモデル"""

    __tablename__ = "recurring_transactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False
    )
    account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("accounts.id"), nullable=True
    )
    type: Mapped[str] = mapped_column(String(10), nullable=False)  # income, expense
    amount: Mapped[int] = mapped_column(Integer, nullable=False)  # 0 = 金額未定
    category_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("categories.id"), nullable=True
    )
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    payment_method_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("payment_methods.id"), nullable=True
    )
    day_of_month: Mapped[int] = mapped_column(Integer, nullable=False)  # 1〜28
    offset_months: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 0=当月, 1=翌月, 2=翌々月
    default_pending: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # 登録時に未確定をデフォルトにする
    adjust_for_holiday: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # 土日祝なら翌営業日に調整
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # NULL=開始日制限なし
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # リレーション
    user: Mapped["User"] = relationship("User", back_populates="recurring_transactions")
    account: Mapped["Account | None"] = relationship("Account", back_populates="recurring_transactions")
    category: Mapped["Category | None"] = relationship(
        "Category", back_populates="recurring_transactions"
    )
    payment_method: Mapped["PaymentMethod | None"] = relationship(
        "PaymentMethod", back_populates="recurring_transactions"
    )
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction", back_populates="recurring_transaction"
    )


class ApiKey(Base):
    """APIキーモデル（CLIツールなど向け）"""

    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False
    )
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("accounts.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # カンマ区切りのスコープ。"*" は全スコープを意味する
    # 有効値: transactions:read, transactions:write, transactions:update, transactions:delete,
    # settings:read, settings:write, settings:update, settings:delete, *
    scopes: Mapped[str] = mapped_column(Text, default="*", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped["User"] = relationship("User", back_populates="api_keys")
    account: Mapped["Account"] = relationship("Account", back_populates="api_keys")


class AppSettings(Base):
    """アプリ設定モデル（キーバリューストア）"""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class ReceiptImage(Base):
    """レシート画像モデル（取引1つにつき0〜1枚）"""

    __tablename__ = "receipt_images"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("transactions.id"), unique=True, nullable=False
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(50), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    ocr_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending"
    )
    ocr_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # OCR 実行時に使用した LLM モデル名
    ocr_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # リレーション
    transaction: Mapped["Transaction"] = relationship(
        "Transaction", back_populates="receipt_image"
    )
    items: Mapped[list["ReceiptItem"]] = relationship(
        "ReceiptItem", back_populates="receipt_image", cascade="all, delete-orphan"
    )


class RecurringReminderSuppressed(Base):
    """月次登録リマインダーの非表示設定（ユーザー × 口座 × 月 単位）"""

    __tablename__ = "recurring_reminder_suppressed"

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    month: Mapped[str] = mapped_column(String(7), primary_key=True)  # YYYY-MM
    reason: Mapped[str] = mapped_column(String(16), nullable=False)  # 'dismissed' | 'registered'


class ReceiptItem(Base):
    """レシート読み取りアイテムモデル"""

    __tablename__ = "receipt_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    receipt_image_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("receipt_images.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    # リレーション
    receipt_image: Mapped["ReceiptImage"] = relationship(
        "ReceiptImage", back_populates="items"
    )
