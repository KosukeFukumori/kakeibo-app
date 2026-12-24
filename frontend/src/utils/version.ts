/**
 * ビルド日時（ISO 8601, UTC）を日本時間・秒単位の読みやすい形式でフォーマットする
 * 例: 2026/08/16 21:59:23 (JST)
 */
export function formatBuildTime(buildTime: string): string {
  if (!buildTime) return '不明'
  const date = new Date(buildTime)
  if (Number.isNaN(date.getTime())) return buildTime
  const formatted = date.toLocaleString('ja-JP', {
    timeZone: 'Asia/Tokyo',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
  return `${formatted} (JST)`
}
