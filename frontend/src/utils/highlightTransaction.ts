/**
 * 保存直後の取引行を一時的にハイライトし、画面外にあればスクロールして見せる。
 *
 * 行には `data-tx-id`、カード引き落としのまとめ行には明細IDを空白区切りで並べた
 * `data-card-tx-ids` を付けておく。明細が展開されていれば明細行を優先する。
 *
 * @returns 対象の行が見つかったかどうか（別の月・フィルタ外なら false）
 */
export function highlightTransaction(id: string): boolean {
  const el =
    document.querySelector<HTMLElement>(`[data-tx-id="${CSS.escape(id)}"]`) ??
    document.querySelector<HTMLElement>(`[data-card-tx-ids~="${CSS.escape(id)}"]`)
  if (!el) return false

  const rect = el.getBoundingClientRect()
  if (rect.top < 64 || rect.bottom > window.innerHeight - 72) {
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    el.scrollIntoView({ block: 'center', behavior: reduceMotion ? 'auto' : 'smooth' })
  }

  // 連続保存でもアニメーションをやり直せるよう、クラスを外して再付与する
  el.classList.remove('row-highlight')
  void el.offsetWidth
  el.classList.add('row-highlight')
  el.addEventListener('animationend', () => el.classList.remove('row-highlight'), { once: true })
  return true
}
