import { ref } from 'vue'
import { defineStore } from 'pinia'

/** App.vue に置いたグローバルな取引追加モーダルの開閉状態 */
export const useTransactionFormStore = defineStore('transactionForm', () => {
  const isOpen = ref(false)
  /** 開くときにあらかじめ添付するレシート */
  const initialReceiptFile = ref<File | null>(null)

  function open(options: { receiptFile?: File } = {}): void {
    initialReceiptFile.value = options.receiptFile ?? null
    isOpen.value = true
  }

  function close(): void {
    isOpen.value = false
    initialReceiptFile.value = null
  }

  return { isOpen, initialReceiptFile, open, close }
})
