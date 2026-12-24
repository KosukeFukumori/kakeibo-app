/** フォーマットユーティリティ */

/**
 * 金額を 123,456円 形式でフォーマットする
 */
export function formatCurrency(amount: number): string {
  return `${amount.toLocaleString('ja-JP')}円`
}

/**
 * 取引タイプと金額から口座への実効影響を符号付きでフォーマットする。
 * income: +金額, expense: -金額（マイナスのamountも正しく扱う）
 * 例: expense, -1000 → "+1,000円"（返金）
 *
 * 増減なし（金額0）は「プラマイゼロ」の意味で "±0円" と表示する。
 * income / expense のどちらでも同じ表記になる。
 */
export function formatTransactionAmount(type: string, amount: number): string {
  const signed = type === 'income' ? amount : -amount
  if (signed === 0) return `±${formatCurrency(0)}`
  return `${signed > 0 ? '+' : ''}${formatCurrency(signed)}`
}

/**
 * 日付文字列（YYYY-MM-DD）を M/D 形式でフォーマットする
 */
export function formatDate(dateStr: string): string {
  if (!dateStr) return ''
  const parts = dateStr.split('-')
  const month = Number(parts[1])
  const day = Number(parts[2])
  if (!Number.isFinite(month) || !Number.isFinite(day) || !parts[1] || !parts[2]) return dateStr
  return `${month}/${day}`
}

/**
 * 日付文字列（YYYY-MM-DD）を YYYY年M月D日 形式でフォーマットする
 */
export function formatDateLong(dateStr: string): string {
  if (!dateStr) return ''
  const parts = dateStr.split('-')
  const year = parts[0]
  const month = Number(parts[1])
  const day = Number(parts[2])
  if (!year || !Number.isFinite(month) || !Number.isFinite(day) || !parts[1] || !parts[2]) {
    return dateStr
  }
  return `${year}/${month}/${day}`
}

/**
 * YYYY-MM 形式の月文字列を YYYY年M月 形式でフォーマットする
 */
export function formatMonth(monthStr: string): string {
  if (!monthStr) return ''
  const parts = monthStr.split('-')
  const year = parts[0]
  const month = Number(parts[1])
  if (!year || !parts[1] || !Number.isFinite(month)) return monthStr
  return `${year}年${month}月`
}

/**
 * Date オブジェクトを YYYY-MM 形式にフォーマットする
 */
export function toMonthStr(date: Date): string {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  return `${year}-${month}`
}

/**
 * YYYY-MM 形式の月を N ヶ月分進める（負の値で戻る）
 */
export function addMonths(monthStr: string, delta: number): string {
  const parts = monthStr.split('-').map(Number)
  const year = parts[0] ?? new Date().getFullYear()
  const month = parts[1] ?? 1
  const date = new Date(year, month - 1 + delta, 1)
  return toMonthStr(date)
}
