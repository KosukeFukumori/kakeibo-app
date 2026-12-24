/**
 * スマホの「戻る」操作でモーダル/オーバーレイより前のページに飛ばないようにするためのガード。
 * 表示時に履歴エントリを1つ積み、popstate（戻る操作）が起きたら実際のページ遷移の代わりに
 * onBack を呼び出す。モーダルが重なっている場合は、一番上（最後に積んだ）ものだけが反応する。
 *
 * 使い方:
 *   let release: (() => void) | null = null
 *   onMounted(() => { release = pushBackGuard(() => emit('close')) })
 *   onBeforeUnmount(() => release?.())
 */

interface Guard {
  onBack: () => void
}

const stack: Guard[] = []
let pendingSyntheticPops = 0

function handlePopState() {
  if (pendingSyntheticPops > 0) {
    pendingSyntheticPops -= 1
    return
  }
  const top = stack.pop()
  top?.onBack()
}

window.addEventListener('popstate', handlePopState)

export function pushBackGuard(onBack: () => void): () => void {
  window.history.pushState({ backGuard: true }, '')
  const guard: Guard = { onBack }
  stack.push(guard)

  let released = false
  return function release() {
    if (released) return
    released = true
    const idx = stack.lastIndexOf(guard)
    if (idx === -1) return // 既に popstate 側で消費済み
    stack.splice(idx, 1)
    pendingSyntheticPops += 1
    window.history.back()
  }
}
