import { onBeforeUnmount, onMounted, type Ref } from 'vue'

/** スワイプと判定する最小の横移動量(px) */
const MIN_DISTANCE = 60
/** 横移動が縦移動の何倍以上ならスワイプとみなすか（縦スクロールとの誤判定防止） */
const DIRECTION_RATIO = 1.8
/** これより長く触れていた場合はスワイプとみなさない(ms) */
const MAX_DURATION = 700
/** スマホ幅のみで有効にする */
const MOBILE_QUERY = '(max-width: 767px)'

/** 横スクロールできる要素や入力部品の上ではスワイプを奪わない */
function isSwipeIgnoredTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return true
  if (!target.closest('main')) return true
  if (target.closest('input, select, textarea, [contenteditable="true"], .handle-col')) return true
  for (let el: Element | null = target; el && el !== document.body; el = el.parentElement) {
    const { overflowX } = getComputedStyle(el)
    if ((overflowX === 'auto' || overflowX === 'scroll') && el.scrollWidth > el.clientWidth) {
      return true
    }
  }
  return false
}

/**
 * 月移動後、どちらの方向へ移動したかをヘッダーの月ラベルの動きで示す。
 * main 側を transform すると内部の position: fixed 要素（追加ボタン等）がずれるため、ラベルだけを動かす。
 */
function playSwipeFeedback(direction: 'prev' | 'next'): void {
  const label = document.querySelector<HTMLElement>('[data-month-label]')
  if (!label || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
  const cls = `month-swipe-${direction}`
  label.classList.remove('month-swipe-prev', 'month-swipe-next')
  void label.offsetWidth
  label.classList.add(cls)
  label.addEventListener('animationend', () => label.classList.remove(cls), { once: true })
}

/**
 * スマホで画面を左右にスワイプして月を移動する。
 * 左スワイプ（指を左へ）で次の月、右スワイプで前の月。
 */
export function useMonthSwipe(options: {
  enabled: Ref<boolean>
  canGoNext: Ref<boolean>
  onPrev: () => void
  onNext: () => void
}): void {
  let startX = 0
  let startY = 0
  let startedAt = 0
  let tracking = false

  function onTouchStart(e: TouchEvent): void {
    tracking =
      options.enabled.value &&
      e.touches.length === 1 &&
      window.matchMedia(MOBILE_QUERY).matches &&
      !isSwipeIgnoredTarget(e.target)
    if (!tracking) return
    const touch = e.touches[0]!
    startX = touch.clientX
    startY = touch.clientY
    startedAt = Date.now()
  }

  function onTouchEnd(e: TouchEvent): void {
    if (!tracking) return
    tracking = false
    const touch = e.changedTouches[0]
    if (!touch || Date.now() - startedAt > MAX_DURATION) return
    const dx = touch.clientX - startX
    const dy = touch.clientY - startY
    if (Math.abs(dx) < MIN_DISTANCE || Math.abs(dx) < Math.abs(dy) * DIRECTION_RATIO) return
    // 長押しドラッグ（並び替え）中や文字選択中は無視する
    if (window.getSelection()?.toString()) return

    if (dx < 0) {
      if (!options.canGoNext.value) return
      options.onNext()
      playSwipeFeedback('next')
    } else {
      options.onPrev()
      playSwipeFeedback('prev')
    }
  }

  function onTouchCancel(): void {
    tracking = false
  }

  onMounted(() => {
    document.addEventListener('touchstart', onTouchStart, { passive: true })
    document.addEventListener('touchend', onTouchEnd, { passive: true })
    document.addEventListener('touchcancel', onTouchCancel, { passive: true })
  })

  onBeforeUnmount(() => {
    document.removeEventListener('touchstart', onTouchStart)
    document.removeEventListener('touchend', onTouchEnd)
    document.removeEventListener('touchcancel', onTouchCancel)
  })
}
