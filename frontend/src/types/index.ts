/** TypeScript 型定義（バックエンドスキーマに対応） */

// ---------------------------------------------------------------------------
// 認証
// ---------------------------------------------------------------------------

export interface SetupRequest {
  username: string
  password: string
  initial_balance: number
}

export interface LoginRequest {
  username: string
  password: string
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
}

/** ログイン画面に出すログイン方法 */
export interface AuthConfig {
  /** SSO のボタンの文字。SSO を使わないときは null */
  oidc_label: string | null
}

export interface OidcStartResponse {
  authorization_url: string
  /** 戻ってきたときに、そのまま送り返す値 */
  transaction: string
}

export interface OidcCallbackRequest {
  code: string
  state: string
  transaction: string
}

export interface RefreshRequest {
  refresh_token: string
}

export interface LogoutRequest {
  refresh_token: string
}

export interface UserCreate {
  username: string
  password: string
  is_admin: boolean
}

export interface UserUpdate {
  is_admin: boolean
}

export interface UserResponse {
  id: string
  username: string
  is_admin: boolean
  /** パスワードの確認先。local: このアプリ / ldap: NAS の LDAP サーバー */
  auth: 'local' | 'ldap'
  created_at: string
}

/** LDAP サーバーのユーザー1人分（ログインの許可の選択用） */
export interface LdapUser {
  name: string
  display_name: string
  /** ログインを許可済みか */
  allowed: boolean
  /** 同名のローカルユーザーがいるか（許可すると LDAP のユーザーに切り替わる） */
  local_exists: boolean
}

export interface LdapUsersResponse {
  enabled: boolean
  server: string | null
  users: LdapUser[]
  /** LDAP サーバーに問い合わせられなかったときのメッセージ */
  error: string | null
}

// ---------------------------------------------------------------------------
// カテゴリ
// ---------------------------------------------------------------------------

export interface CategoryBase {
  name: string
  icon: string | null
  sort_order: number
}

export interface CategoryCreate extends CategoryBase {}

export interface CategoryUpdate {
  name?: string | null
  icon?: string | null
  sort_order?: number | null
}

export interface CategoryResponse extends CategoryBase {
  id: string
}

export interface CategorySummary {
  id: string
  name: string
}

// ---------------------------------------------------------------------------
// 支払い方法
// ---------------------------------------------------------------------------

export type PaymentMethodType =
  | 'cash'
  | 'credit_card'
  | 'debit_card'
  | 'bank_transfer'
  | 'direct_debit'
  | 'prepaid'

export interface PaymentMethodBase {
  name: string
  type: PaymentMethodType
  closing_day: number | null
  settlement_day: number | null
  settlement_offset_months: number | null
  sort_order: number
  is_active: boolean
  adjust_for_holiday: boolean
  annual_usage_tracking: boolean
  annual_usage_start_month: number | null
  annual_usage_start_day: number | null
}

export interface PaymentMethodCreate extends PaymentMethodBase {}

export interface PaymentMethodUpdate {
  name?: string | null
  type?: PaymentMethodType | null
  closing_day?: number | null
  settlement_day?: number | null
  settlement_offset_months?: number | null
  sort_order?: number | null
  is_active?: boolean | null
  adjust_for_holiday?: boolean | null
  annual_usage_tracking?: boolean | null
  annual_usage_start_month?: number | null
  annual_usage_start_day?: number | null
}

export interface PaymentMethodResponse extends PaymentMethodBase {
  id: string
}

export interface PaymentMethodSummary {
  id: string
  name: string
  type: string
}

// ---------------------------------------------------------------------------
// 取引
// ---------------------------------------------------------------------------

export type TransactionType = 'income' | 'expense'
export type TransactionStatus = 'confirmed' | 'pending'

export interface TransactionBase {
  type: TransactionType
  amount: number
  point_usage: number | null
  category_id: string | null
  description: string
  transaction_date: string // YYYY-MM-DD
  payment_method_id: string | null
  status: TransactionStatus
}

export interface TransactionCreate extends TransactionBase {
  override_year_month?: string | null // YYYY-MM: 引き落とし年月の上書き
  allow_reconciled?: boolean // 照合済みの引き落とし月の集計が変わる場合も実行する（false 時はサーバーが 409 で拒否）
}

export interface TransactionUpdate {
  type?: TransactionType | null
  amount?: number | null
  point_usage?: number | null
  category_id?: string | null
  description?: string | null
  transaction_date?: string | null
  payment_method_id?: string | null
  status?: TransactionStatus | null
  override_year_month?: string | null // YYYY-MM: 引き落とし年月の上書き
  allow_reconciled?: boolean // 照合済みの引き落とし月の集計が変わる場合も実行する（false 時はサーバーが 409 で拒否）
}

export interface TransactionResponse extends TransactionBase {
  id: string
  user_id: string
  is_recurring: boolean
  recurring_id: string | null
  settlement_period_id: string | null
  settlement_year_month: string | null
  sort_order: number
  has_receipt: boolean
  deleted_at: string | null
  cancelled_at: string | null
  created_at: string
  updated_at: string
  category: CategorySummary | null
  payment_method: PaymentMethodSummary | null
}

export interface TransactionReorderRequest {
  ordered_ids: string[]
}

// ---------------------------------------------------------------------------
// 残高
// ---------------------------------------------------------------------------

export interface BalanceResponse {
  current_balance: number
  future_payments: number
  future_income: number
  actual_balance: number
}

export interface AnnualUsageItem {
  payment_method_id: string
  payment_method_name: string
  period_start: string
  period_end: string
  total_amount: number
}

// ---------------------------------------------------------------------------
// 月次サマリー（GET /api/reports/monthly-summary）
// ---------------------------------------------------------------------------

export interface MonthlySummaryResponse {
  month: string
  income_total: number
  expense_total: number
  balance: number
}

export interface CategoryBreakdownItem {
  category_id: string | null
  category_name: string
  total_amount: number
  transaction_count: number
  ratio: number
}

export interface CategoryAverageItem {
  category_id: string | null
  category_name: string
  average_amount: number
  median_amount: number
}

export interface DailySummaryItem {
  date: string
  income_total: number
  expense_total: number
  balance: number
}

export interface MonthlyTrendItem {
  month: string
  income_total: number
  expense_total: number
  balance: number
}

export interface MonthlyOverviewResponse {
  month: string
  income_total: number
  expense_total: number
  balance: number
  transaction_count: number
  income_transaction_count: number
  expense_transaction_count: number
  income_by_category: CategoryBreakdownItem[]
  expense_by_category: CategoryBreakdownItem[]
  expense_average_months: number
  expense_average_start_month: string | null
  expense_average_end_month: string | null
  expense_average_by_category: CategoryAverageItem[]
  daily_summaries: DailySummaryItem[]
  monthly_trend: MonthlyTrendItem[]
}

// ---------------------------------------------------------------------------
// カード決済サイクル
// ---------------------------------------------------------------------------

export interface SettlementGroupItem {
  id: string
  transaction_date: string
  description: string
  amount: number
  category: CategorySummary | null
  status: string
  cancelled_at: string | null
}

export interface SettlementGroup {
  payment_method_id: string
  payment_method_name: string
  settlement_date: string
  settlement_period_id: string | null
  year_month: string | null
  total_amount: number
  reconciled: boolean
  transactions: SettlementGroupItem[]
}

export interface SettlementPeriodResponse {
  id: string
  account_id: string
  payment_method_id: string
  year_month: string
  settlement_date: string | null
  reconciled: boolean
  reconciled_at: string | null
  created_at: string
  updated_at: string
}

// ---------------------------------------------------------------------------
// 口座変動ベース表示
// ---------------------------------------------------------------------------

export interface SettlementViewItem {
  display_date: string
  type: TransactionType
  label: string
  amount: number
  is_recurring: boolean
  sort_order: number
  is_card_group: boolean
  payment_method_id: string | null
  payment_method_name: string | null
  payment_method_type: string | null
  period_label: string | null
  settlement_period_id: string | null
  items: SettlementGroupItem[]
  reconciled: boolean
  transaction_id: string | null
  status: string
  cancelled_at: string | null
  running_balance?: number
}

export interface SettlementReorderItem {
  settlement_period_id: string | null  // カードグループ
  transaction_id: string | null        // 個別取引
  sort_order: number
}

export interface SettlementReorderRequest {
  items: SettlementReorderItem[]
}

export interface TransactionWithBalance extends TransactionResponse {
  running_balance: number
}

export interface SettlementViewItemWithBalance extends SettlementViewItem {
  running_balance: number
}

// ---------------------------------------------------------------------------
// PDF 取り込み
// ---------------------------------------------------------------------------

export interface PdfDuplicateCandidate {
  id: string
  transaction_date: string // YYYY-MM-DD
  description: string
  amount: number
}

export interface PdfParsedItem {
  index: number
  transaction_date: string // YYYY-MM-DD
  description: string
  amount: number
  default_import: boolean
  duplicate_candidates: PdfDuplicateCandidate[]
}

export interface PdfDuplicateCheckItem {
  index: number
  transaction_date: string // YYYY-MM-DD
  amount: number
}

export interface PdfDuplicateCheckResult {
  index: number
  duplicate_candidates: PdfDuplicateCandidate[]
}

export interface PdfDuplicateCheckResponse {
  results: PdfDuplicateCheckResult[]
}

export interface PdfImportParseResponse {
  items: PdfParsedItem[]
  settlement_year_month: string | null // YYYY-MM
  pdf_total_amount: number
  /** AI が判定した書類種別 */
  document_type: 'card_statement' | 'receipt' | 'other'
}

export interface PdfImportConfirmItem {
  transaction_date: string // YYYY-MM-DD
  description: string
  amount: number
  payment_method_id: string
  category_id: string | null
}

export interface PdfImportConfirmRequest {
  items: PdfImportConfirmItem[]
  settlement_year_month: string | null
}

export interface PdfImportConfirmResponse {
  created_count: number
}

// ---------------------------------------------------------------------------
// レシート
// ---------------------------------------------------------------------------

export interface ReceiptItemResponse {
  id: string
  name: string
  quantity: number | null
  unit_price: number | null
  amount: number
  sort_order: number
}

export interface ReceiptImageResponse {
  id: string
  transaction_id: string
  filename: string
  mime_type: string
  file_size: number
  ocr_status: 'pending' | 'processing' | 'done' | 'error' | 'skipped'
  ocr_error: string | null
  /** OCR 実行時に使用した LLM モデル名 */
  ocr_model: string | null
  items: ReceiptItemResponse[]
  created_at: string
  updated_at: string
}

export interface ReceiptItemListEntry {
  transaction_id: string
  transaction_date: string
  description: string
  amount: number
  mime_type: string
  ocr_status: string
  ocr_error: string | null
  items: {
    id: string
    name: string
    quantity: number | null
    unit_price: number | null
    amount: number
  }[]
}

export interface ReceiptQuickScanResponse {
  store_name: string | null
  receipt_date: string | null
  total: number
}

// ---------------------------------------------------------------------------
// 月次取引
// ---------------------------------------------------------------------------

export interface RecurringTransactionBase {
  type: TransactionType
  amount: number
  category_id: string | null
  description: string
  payment_method_id: string | null
  day_of_month: number
  offset_months: number
  default_pending: boolean
  adjust_for_holiday: boolean
  start_date: string | null // YYYY-MM-DD, null=開始日制限なし
  end_date: string | null // YYYY-MM-DD
  is_active: boolean
}

export interface RecurringTransactionCreate extends RecurringTransactionBase {}

export interface RecurringTransactionUpdate {
  type?: TransactionType | null
  amount?: number | null
  category_id?: string | null
  description?: string | null
  payment_method_id?: string | null
  day_of_month?: number | null
  offset_months?: number | null
  default_pending?: boolean | null
  adjust_for_holiday?: boolean | null
  start_date?: string | null
  end_date?: string | null
  is_active?: boolean | null
}

export interface RecurringTransactionResponse extends RecurringTransactionBase {
  id: string
  user_id: string
  category: CategorySummary | null
  payment_method: PaymentMethodSummary | null
}

// ---------------------------------------------------------------------------
// 月次一括生成
// ---------------------------------------------------------------------------

export interface MonthlyGeneratePreviewItem {
  recurring_id: string
  description: string
  transaction_date: string // YYYY-MM-DD
  type: TransactionType
  amount: number // 0 = 要入力
  category_id: string | null
  category: CategorySummary | null
  payment_method_id: string | null
  payment_method: PaymentMethodSummary | null
  already_exists: boolean
  default_pending: boolean
}

export interface MonthlyGeneratePreviewResponse {
  month: string
  items: MonthlyGeneratePreviewItem[]
}

export interface MonthlyGenerateConfirmItem {
  recurring_id: string
  transaction_date: string // YYYY-MM-DD
  type: TransactionType
  description: string
  amount: number
  category_id: string | null
  payment_method_id: string | null
  status: TransactionStatus
}

export interface MonthlyGenerateConfirmRequest {
  items: MonthlyGenerateConfirmItem[]
}

export interface MonthlyGenerateConfirmResponse {
  created_count: number
}

// ---------------------------------------------------------------------------
// API キー
// ---------------------------------------------------------------------------

export interface ApiKeyCreate {
  name: string
  scopes: string[]
}

export interface ApiKeyUpdate {
  name?: string
  scopes?: string[]
}

export interface ApiKeyResponse {
  id: string
  account_id: string
  name: string
  scopes: string[]
  created_at: string
  last_used_at: string | null
}

export interface ApiKeyCreatedResponse extends ApiKeyResponse {
  key: string
}

export interface ScopeEndpointInfo {
  method: string
  path: string
  desc: string
}

export interface ScopeInfo {
  value: string
  label: string
  description: string
  color: string
  endpoints: ScopeEndpointInfo[]
}

// ---------------------------------------------------------------------------
// 口座
// ---------------------------------------------------------------------------

export type AccountUserRole = 'owner' | 'member'

export interface AccountCreate {
  name: string
  initial_balance: number
  sort_order?: number
  theme_color?: string
  initialize_defaults?: boolean
  initialize_payment_methods?: boolean
}

export interface AccountUpdate {
  name?: string | null
  initial_balance?: number | null
  sort_order?: number | null
  theme_color?: string | null
}

export interface AccountUserResponse {
  user_id: string
  username: string
  role: AccountUserRole
}

export interface AccountResponse {
  id: string
  name: string
  initial_balance: number
  sort_order: number
  theme_color: string
  created_at: string
  users: AccountUserResponse[]
}

export interface AddUserToAccountRequest {
  user_id: string
  role: AccountUserRole
}
