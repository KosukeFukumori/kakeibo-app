import { onUnmounted, watch, type Ref } from 'vue'

// モーダルが多重に開いてもロック数をカウントして正しく解除するための共有状態
let lockCount = 0
let savedScrollY = 0

function lockBodyScroll(): void {
  if (lockCount === 0) {
    savedScrollY = window.scrollY
    const { style } = document.body
    style.position = 'fixed'
    style.top = `-${savedScrollY}px`
    style.left = '0'
    style.right = '0'
    style.overflow = 'hidden'
  }
  lockCount++
}

function unlockBodyScroll(): void {
  lockCount = Math.max(0, lockCount - 1)
  if (lockCount === 0) {
    const { style } = document.body
    style.position = ''
    style.top = ''
    style.left = ''
    style.right = ''
    style.overflow = ''
    window.scrollTo(0, savedScrollY)
  }
}

/**
 * モーダル/オーバーレイの表示中、背景(body)のスクロールをロックする。
 * スマホでオーバーレイの余白部分をスワイプした際に背景がスクロールされてしまう問題への対策。
 * active が true の間ロックし、false またはコンポーネント破棄時に解除する。
 */
export function useScrollLock(active: Ref<boolean>): void {
  // このコンポーザブルの呼び出し元が実際にロックを取得済みかどうか（マウント時に
  // active が false のまま watch(immediate) が発火しても誤ってアンロック処理
  // （window.scrollTo を含む）が走らないようにするためのガード）
  let isLocked = false

  watch(
    active,
    (value) => {
      if (value && !isLocked) {
        lockBodyScroll()
        isLocked = true
      } else if (!value && isLocked) {
        unlockBodyScroll()
        isLocked = false
      }
    },
    { immediate: true }
  )

  onUnmounted(() => {
    if (isLocked) {
      unlockBodyScroll()
      isLocked = false
    }
  })
}
