/**
 * 取引の「内容」欄に誤って書かれた金額を検出する。
 *
 * 検出対象（いずれも正の整数で、先頭が 0 でないもの）:
 * - 円記号付き: `¥1200` / `￥1,200` / `¥ 1200`
 * - 「円」付き: `1200円` / `1,200 円`
 * - 3桁ごとのカンマ区切り: `1,200`
 * - 3桁以上の独立した数値: `1200` / `コンビニ 1200` / `コンビニ1200`
 *
 * 全角数字・全角カンマ・全角円記号は半角に揃えてから判定する（`１２００` も対象）。
 *
 * 誤検知を避けるための基準:
 * - 円記号・「円」・カンマ区切りのない素の数値は、3桁以上に限る（`シャツ2点` `No.2` などを除外）。
 * - 素の数値は直後が文末か空白でなければならない（`3月分` `2024年` `第123回` `10%` などを除外）。
 * - 素の数値の直前は文頭・空白・日本語などの非 ASCII 文字に限る（`12-345` `iPhone15` `A320` `#1234` などを除外）。
 * - 小数（`1.5`）や、数字・カンマ・ピリオドに続く数値の一部は対象外。
 * - 明らかに金額でない長い数字（注文番号など）を拾わないよう、9桁以上は対象外。
 *
 * 複数見つかった場合は、円記号・「円」・カンマ区切りといった金額らしさの強いものを優先し、同じ強さなら先頭のものを返す。
 */

/** 検出結果 */
export interface DetectedAmount {
  /** 検出した金額 */
  amount: number
  /** 内容欄の中で金額とみなした元の文字列（例: `￥1,200`） */
  matchedText: string
  /** 金額部分を取り除いた後の内容 */
  descriptionWithoutAmount: string
}

/** 金額として扱う上限（8桁まで） */
const MAX_DIGITS = 8

/**
 * 全角の数字・カンマ・ピリオド・円記号を半角に揃える。
 * いずれも1文字→1文字の置換なので、正規化後の位置をそのまま元の文字列に使える。
 */
function normalize(text: string): string {
  return text
    .replace(/[０-９]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) - 0xfee0))
    .replace(/，/g, ',')
    .replace(/．/g, '.')
    .replace(/￥/g, '¥')
}

/** 金額部分を取り除き、前後の空白を整える */
function removeRange(text: string, start: number, end: number): string {
  const before = text.slice(0, start)
  const after = text.slice(end)
  // 「コンビニ 1200 お茶」のように両側が空白で区切られていた場合だけ空白を1つ残す
  const sep = /\s$/.test(before) && /^\s/.test(after) ? ' ' : ''
  return (before.replace(/\s+$/, '') + sep + after.replace(/^\s+/, '')).trim()
}

/**
 * 内容欄のテキストから金額らしい数値を検出する。
 *
 * @returns 金額らしい数値が見つからなければ null
 */
export function detectAmountInDescription(text: string): DetectedAmount | null {
  if (!text) return null
  const s = normalize(text)
  // グループ: 1=円記号部分, 2=数値部分, 3=「円」部分
  const pattern = /(¥\s*)?(\d+(?:,\d{3})*)(\s*円)?/g

  let best: { strong: boolean; start: number; end: number; amount: number } | null = null

  for (const m of s.matchAll(pattern)) {
    const start = m.index
    const end = start + m[0].length
    const yenPrefix = m[1] !== undefined
    const yenSuffix = m[3] !== undefined
    const numText = m[2] ?? ''
    const hasComma = numText.includes(',')
    const digits = numText.replace(/,/g, '')

    const numStart = start + (m[1]?.length ?? 0)
    const numEnd = numStart + numText.length
    const prev = s[numStart - 1] ?? ''
    const next = s[numEnd] ?? ''

    // 先頭 0（電話番号・コード類）や桁数過多は金額とみなさない
    if (digits.startsWith('0') || digits.length > MAX_DIGITS) continue
    // 小数や「1,20」のような崩れたカンマ区切りの一部は対象外
    if (/[.,]/.test(next) || (!yenPrefix && /[\d.,]/.test(prev))) continue

    const strong = yenPrefix || yenSuffix || hasComma
    if (strong) {
      // カンマ区切りのみの場合は、英字に挟まれた識別子（例: `A1,000B`）を除外する
      if (!yenPrefix && !yenSuffix && (/[A-Za-z]/.test(prev) || /[A-Za-z]/.test(next))) continue
    } else {
      if (digits.length < 3) continue
      // 直後は文末か空白のみ（「3月分」「2024年」「10%」などを除外）
      if (next !== '' && !/\s/.test(next)) continue
      // 直前は文頭・空白・非 ASCII 文字のみ（「12-345」「iPhone15」「#1234」などを除外）
      if (prev !== '' && !/\s/.test(prev) && /[\x21-\x7e]/.test(prev)) continue
    }

    const amount = Number(digits)
    if (!Number.isSafeInteger(amount) || amount <= 0) continue

    if (best === null || (strong && !best.strong)) {
      best = { strong, start, end, amount }
      // 強い候補が見つかればそれ以上探す必要はない
      if (strong) break
    }
  }

  if (best === null) return null
  return {
    amount: best.amount,
    matchedText: text.slice(best.start, best.end),
    descriptionWithoutAmount: removeRange(text, best.start, best.end),
  }
}
