import { ref } from 'vue'
import { defineStore } from 'pinia'

export interface ConfirmOptions {
  confirmLabel?: string
  cancelLabel?: string
  /** 危険な操作（削除など）の場合 true にするとボタンが赤くなる */
  dangerous?: boolean
  /** true の場合、確認ボタンを左・キャンセルボタンを右に入れ替え、左右均等幅で表示する */
  reverseButtons?: boolean
}

interface ConfirmDialog {
  message: string
  options: ConfirmOptions
  resolve: (value: boolean) => void
}

export const useConfirmStore = defineStore('confirm', () => {
  const dialog = ref<ConfirmDialog | null>(null)

  function confirm(message: string, options: ConfirmOptions = {}): Promise<boolean> {
    return new Promise((resolve) => {
      dialog.value = { message, options, resolve }
    })
  }

  function respond(result: boolean): void {
    dialog.value?.resolve(result)
    dialog.value = null
  }

  return { dialog, confirm, respond }
})

/** コンポーネント内で使うコンポーザブル */
export function useConfirm(): (message: string, options?: ConfirmOptions) => Promise<boolean> {
  const store = useConfirmStore()
  return store.confirm
}
