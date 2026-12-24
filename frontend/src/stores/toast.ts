import { ref } from 'vue'
import { defineStore } from 'pinia'

export type ToastType = 'success' | 'error' | 'warning' | 'info'

/** トースト内に表示する操作ボタン（「元に戻す」など） */
export interface ToastAction {
  label: string
  handler: () => void | Promise<void>
}

export interface Toast {
  id: number
  message: string
  type: ToastType
  action?: ToastAction
}

/**
 * 種類ごとの既定の表示時間（ミリ秒）。0 は自動で消さない。
 * エラーは読み落とすと対処できないため、利用者が閉じるまで残す。
 */
const DEFAULT_DURATION: Record<ToastType, number> = {
  success: 3500,
  info: 3500,
  warning: 6000,
  error: 0,
}

interface ToastTimer {
  handle: ReturnType<typeof setTimeout> | null
  remaining: number
  startedAt: number
}

export const useToastStore = defineStore('toast', () => {
  const toasts = ref<Toast[]>([])
  const timers = new Map<number, ToastTimer>()
  let nextId = 0

  function startTimer(id: number, ms: number): void {
    if (ms <= 0) return
    timers.set(id, {
      handle: setTimeout(() => dismiss(id), ms),
      remaining: ms,
      startedAt: Date.now(),
    })
  }

  function show(
    message: string,
    type: ToastType = 'info',
    duration?: number,
    action?: ToastAction,
  ): void {
    const ms = duration ?? DEFAULT_DURATION[type]
    // 同じ内容が表示中なら積み重ねず、表示時間だけ延長する
    const existing = toasts.value.find(
      (t) => t.message === message && t.type === type && !t.action && !action,
    )
    if (existing) {
      clearTimer(existing.id)
      startTimer(existing.id, ms)
      return
    }
    const id = ++nextId
    toasts.value.push({ id, message, type, action })
    startTimer(id, ms)
  }

  function clearTimer(id: number): void {
    const timer = timers.get(id)
    if (timer?.handle) clearTimeout(timer.handle)
    timers.delete(id)
  }

  function dismiss(id: number): void {
    clearTimer(id)
    const idx = toasts.value.findIndex((t) => t.id === id)
    if (idx !== -1) toasts.value.splice(idx, 1)
  }

  /** マウスを乗せている間・フォーカス中は自動で消さない */
  function pause(id: number): void {
    const timer = timers.get(id)
    if (!timer?.handle) return
    clearTimeout(timer.handle)
    timer.handle = null
    timer.remaining -= Date.now() - timer.startedAt
  }

  function resume(id: number): void {
    const timer = timers.get(id)
    if (!timer || timer.handle) return
    // 離した直後に消えると読み切れないので最低 1.5 秒は残す
    startTimer(id, Math.max(timer.remaining, 1500))
  }

  /** 操作ボタンを実行してトーストを閉じる */
  async function runAction(toast: Toast): Promise<void> {
    dismiss(toast.id)
    await toast.action?.handler()
  }

  return { toasts, show, dismiss, pause, resume, runAction }
})

/** コンポーネント内で使うコンポーザブル */
export function useToast(): (
  message: string,
  type?: ToastType,
  duration?: number,
  action?: ToastAction,
) => void {
  const store = useToastStore()
  return store.show
}
