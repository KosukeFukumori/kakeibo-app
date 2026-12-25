"""Pydantic スキーマ定義"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.utils.date_utils import today_jst

# ---------------------------------------------------------------------------
# 口座
# ---------------------------------------------------------------------------


class AccountCreate(BaseModel):
    """口座作成リクエスト"""

    name: str = Field(..., min_length=1, max_length=100)
    initial_balance: int = Field(0, ge=0)
    sort_order: int = 0
    theme_color: str = Field("#1a56a0", max_length=20)
    initialize_defaults: bool = Field(False, description="初期カテゴリを自動作成するか")
    initialize_payment_methods: bool = Field(False, description="初期支払い方法を自動作成するか")


class AccountUpdate(BaseModel):
    """口座更新リクエスト（部分更新）"""

    name: str | None = Field(None, min_length=1, max_length=100)
    initial_balance: int | None = Field(None, ge=0)
    sort_order: int | None = None
    theme_color: str | None = Field(None, max_length=20)


class AccountUserResponse(BaseModel):
    """口座に紐付いたユーザー情報"""

    user_id: str
    username: str
    role: str

    model_config = {"from_attributes": True}


class AccountResponse(BaseModel):
    """口座レスポンス"""

    id: str
    name: str
    initial_balance: int
    sort_order: int
    theme_color: str
    created_at: datetime
    users: list[AccountUserResponse] = []

    model_config = {"from_attributes": True}


class AddUserToAccountRequest(BaseModel):
    """口座へのユーザー追加リクエスト"""

    user_id: str
    role: str = Field("member", pattern="^(owner|member)$")


# ---------------------------------------------------------------------------
# 認証
# ---------------------------------------------------------------------------


class SetupRequest(BaseModel):
    """初回セットアップリクエスト"""

    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=8)
    initial_balance: int = Field(..., ge=0, description="初期口座残高（円）")


class UserCreate(BaseModel):
    """ユーザー作成リクエスト（管理者専用）"""

    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=8)
    is_admin: bool = False


class LocalPasswordRequest(BaseModel):
    """LDAP のユーザーをローカルのユーザーに戻すときの、新しいパスワード（管理者専用）"""

    password: str = Field(..., min_length=8)


class UserUpdate(BaseModel):
    """ユーザー更新リクエスト（管理者専用）"""

    is_admin: bool


class UserResponse(BaseModel):
    """ユーザーレスポンス"""

    id: str
    username: str
    is_admin: bool
    # パスワードの確認先。local: このアプリ / ldap: NAS の LDAP サーバー
    auth: Literal["local", "ldap"]
    created_at: datetime

    model_config = {"from_attributes": True}


class LdapUserResponse(BaseModel):
    """LDAP サーバーのユーザー1人分（ログインの許可の選択用）"""

    name: str
    display_name: str
    # ログインを許可済みか
    allowed: bool
    # 同名のローカルユーザーがいるか（許可すると、そのユーザーは LDAP のユーザーに切り替わる）
    local_exists: bool


class LdapUsersResponse(BaseModel):
    """LDAP のユーザー一覧レスポンス"""

    enabled: bool
    # 接続先（無効のときは None）
    server: str | None
    users: list[LdapUserResponse]
    # LDAP サーバーに問い合わせられなかったときのメッセージ
    error: str | None


class LdapUsersUpdate(BaseModel):
    """ログインを許可する LDAP ユーザーの指定"""

    names: list[str]


class ChangePasswordRequest(BaseModel):
    """パスワード変更リクエスト"""

    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8)


class LoginRequest(BaseModel):
    """ログインリクエスト"""

    username: str
    password: str


class TokenResponse(BaseModel):
    """トークンレスポンス"""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class AuthConfigResponse(BaseModel):
    """ログイン画面に出すログイン方法"""

    # SSO のボタンの文字。SSO を使わないときは None
    oidc_label: str | None


class OidcStartResponse(BaseModel):
    """SSO でのログインの開始"""

    authorization_url: str
    # 戻ってきたときに /oidc/callback へそのまま渡す値（署名つき）
    transaction: str


class OidcCallbackRequest(BaseModel):
    """SSO から戻ってきたブラウザが送る値"""

    code: str = Field(min_length=1)
    state: str = Field(min_length=1)
    transaction: str = Field(min_length=1)


class RefreshRequest(BaseModel):
    """リフレッシュトークンリクエスト"""

    refresh_token: str


class LogoutRequest(BaseModel):
    """ログアウトリクエスト"""

    refresh_token: str


# ---------------------------------------------------------------------------
# カテゴリ
# ---------------------------------------------------------------------------


class CategoryBase(BaseModel):
    """カテゴリ共通フィールド"""

    name: str = Field(..., min_length=1, max_length=100)
    icon: str | None = None
    sort_order: int = 0


class CategoryCreate(CategoryBase):
    """カテゴリ作成リクエスト"""


class CategoryReorderRequest(BaseModel):
    """カテゴリ並び替えリクエスト"""

    ordered_ids: list[str]


class CategoryUpdate(BaseModel):
    """カテゴリ更新リクエスト（部分更新）"""

    name: str | None = Field(None, min_length=1, max_length=100)
    icon: str | None = None
    sort_order: int | None = None


class CategoryResponse(CategoryBase):
    """カテゴリレスポンス"""

    id: str

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# 支払い方法
# ---------------------------------------------------------------------------

PaymentMethodType = Literal[
    "cash", "credit_card", "debit_card", "bank_transfer", "direct_debit", "prepaid"
]


class PaymentMethodBase(BaseModel):
    """支払い方法共通フィールド"""

    name: str = Field(..., min_length=1, max_length=100)
    type: PaymentMethodType
    closing_day: int | None = Field(None, ge=1, le=31)
    settlement_day: int | None = Field(None, ge=1, le=31)
    settlement_offset_months: int | None = Field(None, ge=0)
    sort_order: int = 0
    is_active: bool = True
    adjust_for_holiday: bool = False
    annual_usage_tracking: bool = False
    annual_usage_start_month: int | None = Field(None, ge=1, le=12)
    annual_usage_start_day: int | None = Field(None, ge=1, le=31)


class PaymentMethodCreate(PaymentMethodBase):
    """支払い方法作成リクエスト"""


class PaymentMethodUpdate(BaseModel):
    """支払い方法更新リクエスト（部分更新）"""

    name: str | None = Field(None, min_length=1, max_length=100)
    type: PaymentMethodType | None = None
    closing_day: int | None = Field(None, ge=1, le=31)
    settlement_day: int | None = Field(None, ge=1, le=31)
    settlement_offset_months: int | None = Field(None, ge=0)
    sort_order: int | None = None
    is_active: bool | None = None
    adjust_for_holiday: bool | None = None
    annual_usage_tracking: bool | None = None
    annual_usage_start_month: int | None = Field(None, ge=1, le=12)
    annual_usage_start_day: int | None = Field(None, ge=1, le=31)


class PaymentMethodResponse(PaymentMethodBase):
    """支払い方法レスポンス"""

    id: str

    model_config = {"from_attributes": True}


class PaymentMethodReorderRequest(BaseModel):
    """支払い方法並び替えリクエスト"""

    ordered_ids: list[str]


class UpdateSettlementPeriodRequest(BaseModel):
    """引き落とし期間の更新リクエスト（部分更新）"""

    settlement_date: date | None = None
    reconciled: bool | None = None


class SettlementPeriodResponse(BaseModel):
    """引き落とし期間レスポンス"""

    id: str
    account_id: str
    payment_method_id: str
    year_month: str
    settlement_date: date | None = None
    reconciled: bool = False
    reconciled_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# 取引
# ---------------------------------------------------------------------------

TransactionType = Literal["income", "expense"]
TransactionStatus = Literal["confirmed", "pending"]


def _validate_transaction_date(v: date) -> date:
    """取引日が現在から2年以内かを検証する（入力スキーマ用）"""
    today = today_jst()
    try:
        min_date = date(today.year - 2, today.month, today.day)
    except ValueError:
        min_date = date(today.year - 2, today.month, 28)
    try:
        max_date = date(today.year + 2, today.month, today.day)
    except ValueError:
        max_date = date(today.year + 2, today.month, 28)
    if v < min_date or v > max_date:
        raise ValueError("取引日は現在から2年以内の日付を指定してください")
    return v


class TransactionBase(BaseModel):
    """取引共通フィールド"""

    type: TransactionType
    amount: int = Field(..., description="取引金額（実質支払額 = 元の金額 - point_usage）")
    point_usage: int | None = Field(None, ge=0, description="ポイント利用額（支出のみ）")
    category_id: str | None = None
    description: str = ""
    transaction_date: date
    payment_method_id: str | None = None
    status: TransactionStatus = "confirmed"


class TransactionCreate(TransactionBase):
    """取引作成リクエスト"""

    @field_validator("transaction_date")
    @classmethod
    def validate_transaction_date(cls, v: date) -> date:
        return _validate_transaction_date(v)

    override_year_month: str | None = Field(
        None,
        description="引き落とし年月の上書き（YYYY-MM）。省略時は取引日と支払い方法から自動算出",
        pattern=r"^\d{4}-\d{2}$",
    )
    allow_reconciled: bool = Field(
        False,
        description="照合済みの引き落とし月の集計が変わる場合でも実行するか。false のときは 409 で拒否する",
    )


class TransactionUpdate(BaseModel):
    """取引更新リクエスト（部分更新）"""

    type: TransactionType | None = None
    amount: int | None = Field(None, ge=0, description="取引金額（実質支払額 = 元の金額 - point_usage）。point_usage を変更する場合はこちらも合わせて更新すること")
    point_usage: int | None = Field(None, ge=0, description="ポイント利用額（支出のみ）")
    category_id: str | None = None
    description: str | None = None
    transaction_date: date | None = None
    payment_method_id: str | None = None
    status: TransactionStatus | None = None
    override_year_month: str | None = Field(
        None,
        description="引き落とし年月の上書き（YYYY-MM）。省略時は取引日と支払い方法から自動算出",
        pattern=r"^\d{4}-\d{2}$",
    )
    allow_reconciled: bool = Field(
        False,
        description="照合済みの引き落とし月の集計が変わる場合でも実行するか。false のときは 409 で拒否する",
    )

    @field_validator("transaction_date")
    @classmethod
    def validate_transaction_date(cls, v: date | None) -> date | None:
        if v is None:
            return v
        return _validate_transaction_date(v)


class CategorySummary(BaseModel):
    """取引レスポンス内のカテゴリ概要"""

    id: str
    name: str

    model_config = {"from_attributes": True}


class PaymentMethodSummary(BaseModel):
    """取引レスポンス内の支払い方法概要"""

    id: str
    name: str
    type: str

    model_config = {"from_attributes": True}


class TransactionResponse(TransactionBase):
    """取引レスポンス"""

    id: str
    user_id: str
    is_recurring: bool
    recurring_id: str | None
    sort_order: int
    settlement_period_id: str | None = None
    settlement_year_month: str | None = None
    has_receipt: bool = False
    deleted_at: datetime | None = None
    cancelled_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    category: CategorySummary | None = None
    payment_method: PaymentMethodSummary | None = None

    model_config = {"from_attributes": True}

    @model_validator(mode="before")
    @classmethod
    def extract_settlement_year_month(cls, data: object) -> object:
        """settlement_period リレーションから year_month を取り出す"""
        sp = getattr(data, "settlement_period", None)
        if sp is not None and getattr(data, "settlement_year_month", None) is None:
            try:
                data.__dict__["settlement_year_month"] = sp.year_month  # type: ignore[union-attr]
            except (AttributeError, TypeError):
                pass
        # receipt_image の有無を has_receipt にセット
        ri = getattr(data, "receipt_image", None)
        if ri is not None and getattr(data, "has_receipt", None) is None:
            data.__dict__["has_receipt"] = True
        return data


class TransactionReorderRequest(BaseModel):
    """取引並び替えリクエスト（同一日付内の順序変更）"""

    ordered_ids: list[str]


# ---------------------------------------------------------------------------
# 定期取引
# ---------------------------------------------------------------------------


class RecurringTransactionBase(BaseModel):
    """定期取引共通フィールド"""

    type: TransactionType
    amount: int = Field(..., ge=0)
    category_id: str | None = None
    description: str = ""
    payment_method_id: str | None = None
    day_of_month: int = Field(..., ge=1, le=31)
    offset_months: int = Field(0, ge=0, le=12)
    default_pending: bool = False
    adjust_for_holiday: bool = False
    start_date: date | None = None
    end_date: date | None = None
    is_active: bool = True

    @field_validator("day_of_month")
    @classmethod
    def validate_day_of_month(cls, v: int) -> int:
        if not (1 <= v <= 28 or v == 31):
            raise ValueError("day_of_month は 1〜28（特定日）または 31（末日）で指定してください")
        return v


class RecurringTransactionCreate(RecurringTransactionBase):
    """定期取引作成リクエスト"""


class RecurringTransactionUpdate(BaseModel):
    """定期取引更新リクエスト（部分更新）"""

    type: TransactionType | None = None
    amount: int | None = Field(None, ge=0)
    category_id: str | None = None
    description: str | None = None
    payment_method_id: str | None = None
    day_of_month: int | None = Field(None, ge=1, le=31)
    offset_months: int | None = Field(None, ge=0, le=12)
    default_pending: bool | None = None
    adjust_for_holiday: bool | None = None
    start_date: date | None = None
    end_date: date | None = None
    is_active: bool | None = None


class RecurringTransactionResponse(RecurringTransactionBase):
    """定期取引レスポンス"""

    id: str
    user_id: str
    category: CategorySummary | None = None
    payment_method: PaymentMethodSummary | None = None

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# 残高
# ---------------------------------------------------------------------------


class BalanceResponse(BaseModel):
    """残高レスポンス"""

    current_balance: int = Field(..., description="現在の口座残高")
    future_payments: int = Field(..., description="今後の支払い予定額")
    future_income: int = Field(..., description="今後の収入予定額")
    actual_balance: int = Field(..., description="実残高（将来の支払い・収入を加味）")


class AnnualUsageItem(BaseModel):
    """カード別年間利用額"""

    payment_method_id: str
    payment_method_name: str
    period_start: date
    period_end: date
    total_amount: int


# ---------------------------------------------------------------------------
# カード決済サイクル
# ---------------------------------------------------------------------------


class SettlementGroupItem(BaseModel):
    """決済グループ内の個別取引"""

    id: str
    transaction_date: date
    description: str
    amount: int
    category: CategorySummary | None = None
    status: str
    cancelled_at: datetime | None = None


class SettlementGroup(BaseModel):
    """決済グループ（同一カード・同一引き落とし期間）"""

    payment_method_id: str
    payment_method_name: str
    settlement_date: date
    settlement_period_id: str | None = None
    year_month: str | None = None
    total_amount: int
    reconciled: bool = False
    transactions: list[SettlementGroupItem]


class SettlementCalculationResponse(BaseModel):
    """決済日計算レスポンス"""

    settlement_month: str | None = None
    settlement_date: date | None = None


# ---------------------------------------------------------------------------
# 口座変動ベース表示
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# PDF 取り込み
# ---------------------------------------------------------------------------


class PdfDuplicateCandidate(BaseModel):
    """重複候補の既存取引"""

    id: str
    transaction_date: date
    description: str
    amount: int


class PdfParsedItem(BaseModel):
    """PDF から解析した明細 1 件"""

    index: int
    transaction_date: date
    description: str
    amount: int
    default_import: bool
    duplicate_candidates: list[PdfDuplicateCandidate] = []


class PdfImportParseResponse(BaseModel):
    """PDF 解析レスポンス"""

    items: list[PdfParsedItem]
    settlement_year_month: str | None  # 引き落とし年月（YYYY-MM）
    pdf_total_amount: int
    # AI が判定した書類種別。receipt のときフロントは取引登録のレシート読み取りへ誘導する
    document_type: Literal["card_statement", "receipt", "other"] = "card_statement"


class PdfDuplicateCheckItem(BaseModel):
    """重複再チェック対象の明細 1 件"""

    index: int
    transaction_date: date
    amount: int


class PdfDuplicateCheckRequest(BaseModel):
    """重複再チェックリクエスト（カードを後から選択した場合などに使用）"""

    items: list[PdfDuplicateCheckItem]
    payment_method_id: str


class PdfDuplicateCheckResult(BaseModel):
    """重複再チェック結果 1 件"""

    index: int
    duplicate_candidates: list[PdfDuplicateCandidate]


class PdfDuplicateCheckResponse(BaseModel):
    """重複再チェックレスポンス"""

    results: list[PdfDuplicateCheckResult]


class PdfImportConfirmItem(BaseModel):
    """確定登録する明細 1 件"""

    transaction_date: date
    description: str
    amount: int
    payment_method_id: str
    category_id: str | None = None


class PdfImportConfirmRequest(BaseModel):
    """PDF 取り込み確定リクエスト"""

    items: list[PdfImportConfirmItem]
    settlement_year_month: str | None = None  # ユーザーが調整した引き落とし年月（YYYY-MM）


class PdfImportConfirmResponse(BaseModel):
    """PDF 取り込み確定レスポンス"""

    created_count: int


class SettlementViewItem(BaseModel):
    """口座変動ベース表示の1行"""

    display_date: date
    type: Literal["income", "expense"]
    label: str
    amount: int
    is_recurring: bool
    sort_order: int = 0
    # credit_card グループの場合
    is_card_group: bool = False
    payment_method_id: str | None = None
    payment_method_name: str | None = None
    payment_method_type: str | None = None
    period_label: str | None = None  # 例: "2/21〜3/20"
    items: list[SettlementGroupItem] = []
    settlement_period_id: str | None = None  # SettlementPeriod の ID
    reconciled: bool = False  # カードグループのみ意味を持つ（明細照合済みか）
    # 個別取引の場合
    transaction_id: str | None = None
    status: str = "confirmed"
    cancelled_at: datetime | None = None  # 個別取引のみ（カードグループはNone）


class SettlementReorderItem(BaseModel):
    """口座変動ベース並び替えの1アイテム"""

    settlement_period_id: str | None = None  # カードグループの場合
    transaction_id: str | None = None  # 個別取引の場合
    sort_order: int


class SettlementReorderRequest(BaseModel):
    """口座変動ベース並び替えリクエスト（同一display_date内）"""

    items: list[SettlementReorderItem]


# ---------------------------------------------------------------------------
# 月次一括生成
# ---------------------------------------------------------------------------


class MonthlyGeneratePreviewItem(BaseModel):
    """月次生成プレビューの1件"""

    recurring_id: str
    description: str
    transaction_date: date
    type: TransactionType
    amount: int  # 0 = 金額未定（UIで入力）
    category_id: str | None
    category: CategorySummary | None
    payment_method_id: str | None
    payment_method: PaymentMethodSummary | None
    already_exists: bool  # 同日付で既に登録済みかどうか
    default_pending: bool  # テンプレートの未確定デフォルト設定


class MonthlyGeneratePreviewResponse(BaseModel):
    """月次生成プレビューレスポンス"""

    month: str
    items: list[MonthlyGeneratePreviewItem]


class MonthlyGenerateConfirmItem(BaseModel):
    """月次生成確定の1件"""

    recurring_id: str
    transaction_date: date
    type: TransactionType
    description: str
    amount: int
    category_id: str | None = None
    payment_method_id: str | None = None
    status: TransactionStatus = "confirmed"


class MonthlyGenerateConfirmRequest(BaseModel):
    """月次生成確定リクエスト"""

    items: list[MonthlyGenerateConfirmItem]


class MonthlyGenerateConfirmResponse(BaseModel):
    """月次生成確定レスポンス"""

    created_count: int


# ---------------------------------------------------------------------------
# レポート
# ---------------------------------------------------------------------------


class MonthlySummaryResponse(BaseModel):
    """月次収支サマリーレスポンス"""

    month: str  # YYYY-MM 形式
    income_total: int  # 収入合計（円）
    expense_total: int  # 支出合計（円）
    balance: int  # 差額（収入 - 支出）


class CategoryBreakdownItem(BaseModel):
    """カテゴリ別集計の1件"""

    category_id: str | None = None
    category_name: str
    total_amount: int
    transaction_count: int
    ratio: float


class CategoryAverageItem(BaseModel):
    """カテゴリ別の月平均集計の1件"""

    category_id: str | None = None
    category_name: str
    average_amount: int
    median_amount: int


class DailySummaryItem(BaseModel):
    """日別収支の1件"""

    date: date
    income_total: int
    expense_total: int
    balance: int


class MonthlyTrendItem(BaseModel):
    """月次推移の1件"""

    month: str
    income_total: int
    expense_total: int
    balance: int


class MonthlyOverviewResponse(BaseModel):
    """月次分析レポートレスポンス"""

    month: str
    income_total: int
    expense_total: int
    balance: int
    transaction_count: int
    income_transaction_count: int
    expense_transaction_count: int
    income_by_category: list[CategoryBreakdownItem]
    expense_by_category: list[CategoryBreakdownItem]
    expense_average_months: int
    expense_average_start_month: str | None = None
    expense_average_end_month: str | None = None
    expense_average_by_category: list[CategoryAverageItem]
    daily_summaries: list[DailySummaryItem]
    monthly_trend: list[MonthlyTrendItem]


# ---------------------------------------------------------------------------
# API キー
# ---------------------------------------------------------------------------


class ApiKeyCreate(BaseModel):
    """APIキー作成リクエスト"""

    name: str = Field(..., min_length=1, max_length=100, description="キーの用途を示す名前")
    scopes: list[str] = Field(
        default_factory=lambda: ["*"],
        description=(
            "スコープ一覧。* で全アクセス。有効値: transactions:read, transactions:write, "
            "transactions:update, transactions:delete, settings:read, settings:write, "
            "settings:update, settings:delete, *"
        ),
    )


class ApiKeyUpdate(BaseModel):
    """APIキー更新リクエスト（名前・スコープを後から変更する）"""

    name: str | None = Field(None, min_length=1, max_length=100, description="キーの用途を示す名前")
    scopes: list[str] | None = Field(
        None,
        description=(
            "スコープ一覧。* で全アクセス。有効値: transactions:read, transactions:write, "
            "transactions:update, transactions:delete, settings:read, settings:write, "
            "settings:update, settings:delete, *"
        ),
    )


class ApiKeyResponse(BaseModel):
    """APIキーレスポンス（平文は含まない）"""

    id: str
    account_id: str
    name: str
    scopes: list[str]
    created_at: datetime
    last_used_at: datetime | None = None

    model_config = {"from_attributes": True}

    @field_validator("scopes", mode="before")
    @classmethod
    def _parse_scopes(cls, v: object) -> list[str]:
        """DB のカンマ区切り文字列をリストに変換する"""
        if isinstance(v, str):
            return [s.strip() for s in v.split(",") if s.strip()]
        return list(v)  # type: ignore[arg-type]


class ApiKeyCreatedResponse(ApiKeyResponse):
    """APIキー作成直後のレスポンス（平文キーを1度だけ返す）"""

    key: str = Field(..., description="平文APIキー。この画面にのみ表示されます")


# ---------------------------------------------------------------------------
# 自動カテゴリ推測
# ---------------------------------------------------------------------------


class SuggestRequest(BaseModel):
    """カテゴリ・支払方法の自動推測リクエスト"""

    description: str = Field(..., description="取引の説明（店名など）")
    type: str = Field(..., description="取引種別: income または expense")
    mode: str = Field("all", description="推測モード: all / text_and_embedding / llm")


class SuggestResultItem(BaseModel):
    """推測候補の1件"""

    category_id: str | None = None
    category_name: str | None = None
    payment_method_id: str | None = None
    payment_method_name: str | None = None
    confidence: str = Field(..., description="信頼度: high / medium / low")
    source: str = Field(..., description="推測ソース: text_match / embedding / llm / none")


class SuggestResponse(BaseModel):
    """カテゴリ・支払方法の自動推測レスポンス（最大3件）"""

    results: list[SuggestResultItem] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# レシート
# ---------------------------------------------------------------------------


class ReceiptItemResponse(BaseModel):
    """レシート読み取りアイテム1件"""

    id: str
    name: str
    quantity: float | None = None
    unit_price: int | None = None
    amount: int
    sort_order: int

    model_config = {"from_attributes": True}


class ReceiptQuickScanResponse(BaseModel):
    """レシートクイックスキャン結果（DB保存なし・取引登録前の自動入力用）

    店名・日付・合計のみ。明細は登録後の詳細OCRで取得する。
    """

    store_name: str | None = None
    receipt_date: str | None = None  # YYYY-MM-DD
    total: int = 0


class ReceiptImageResponse(BaseModel):
    """レシート画像レスポンス"""

    id: str
    transaction_id: str
    filename: str
    mime_type: str
    file_size: int
    ocr_status: str = "done"
    ocr_error: str | None = None
    ocr_model: str | None = None
    items: list[ReceiptItemResponse] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


