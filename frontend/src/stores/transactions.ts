/** 取引データ管理ストア */

import { defineStore } from 'pinia'
import { ref } from 'vue'
import {
  cancelTransaction,
  createTransaction,
  deleteTransaction,
  listTransactionsByDate,
  listTransactionsBySettlement,
  restoreTransaction,
  uncancelTransaction,
  updateTransaction,
} from '@/api/transactions'
import { getBalance, getBalanceAtMonthStart, getMonthlySummary } from '@/api/balance'
import { useAccountStore } from '@/stores/account'
import type {
  BalanceResponse,
  MonthlySummaryResponse,
  SettlementViewItem,
  TransactionCreate,
  TransactionResponse,
  TransactionUpdate,
} from '@/types'

export const useTransactionStore = defineStore('transactions', () => {
  const transactions = ref<TransactionResponse[]>([])
  const settlementItems = ref<SettlementViewItem[]>([])
  const balance = ref<BalanceResponse | null>(null)
  const monthlySummary = ref<MonthlySummaryResponse | null>(null)
  const monthStartBalance = ref<number>(0)
  const currentMonth = ref<string>('')
  const viewMode = ref<'transaction_date' | 'settlement'>('transaction_date')
  const isLoading = ref(false)
  const error = ref<string | null>(null)
  /**
   * 画面外（トーストの「元に戻す」など）で取引が変わったことを各画面に知らせる通し番号。
   * 取引を表示している画面はこれを watch して再取得する。
   */
  const changeRevision = ref(0)

  function getAccountId(): string {
    const accountStore = useAccountStore()
    if (!accountStore.currentAccountId) throw new Error('口座が選択されていません')
    return accountStore.currentAccountId
  }

  /** 月別取引一覧を取得する（利用日ベース） */
  async function fetchByDate(month: string): Promise<void> {
    isLoading.value = true
    error.value = null
    try {
      transactions.value = await listTransactionsByDate(getAccountId(), month)
      currentMonth.value = month
      viewMode.value = 'transaction_date'
    } catch (e) {
      error.value = '取引の取得に失敗しました'
      throw e
    } finally {
      isLoading.value = false
    }
  }

  /** 月別取引一覧を取得する（口座変動ベース） */
  async function fetchBySettlement(month: string): Promise<void> {
    isLoading.value = true
    error.value = null
    try {
      const accountId = getAccountId()
      ;[settlementItems.value, monthStartBalance.value] = await Promise.all([
        listTransactionsBySettlement(accountId, month),
        getBalanceAtMonthStart(accountId, month),
      ])
      currentMonth.value = month
      viewMode.value = 'settlement'
    } catch (e) {
      error.value = '取引の取得に失敗しました'
      throw e
    } finally {
      isLoading.value = false
    }
  }

  /** 口座残高を取得する */
  async function fetchBalance(): Promise<void> {
    balance.value = await getBalance(getAccountId())
  }

  /** 月次収支サマリーを取得する */
  async function fetchMonthlySummary(month: string): Promise<void> {
    try {
      monthlySummary.value = await getMonthlySummary(getAccountId(), month)
    } catch {
      // サマリーはベストエフォート
      monthlySummary.value = null
    }
  }

  /** 取引を追加する */
  async function addTransaction(data: TransactionCreate): Promise<TransactionResponse> {
    const created = await createTransaction(getAccountId(), data)
    // 現在の月の取引であれば一覧に追加
    if (data.transaction_date.startsWith(currentMonth.value)) {
      transactions.value.unshift(created)
      transactions.value.sort(
        (a, b) =>
          new Date(b.transaction_date).getTime() - new Date(a.transaction_date).getTime(),
      )
    }
    // 残高を更新
    await fetchBalance()
    return created
  }

  /** 取引を更新する */
  async function editTransaction(
    id: string,
    data: TransactionUpdate,
  ): Promise<TransactionResponse> {
    const updated = await updateTransaction(getAccountId(), id, data)
    const idx = transactions.value.findIndex((t) => t.id === id)
    if (idx !== -1) transactions.value[idx] = updated
    // 残高を更新
    await fetchBalance()
    return updated
  }

  /** 取引を削除する */
  async function removeTransaction(id: string): Promise<void> {
    await deleteTransaction(getAccountId(), id)
    transactions.value = transactions.value.filter((t) => t.id !== id)
    // 残高を更新
    await fetchBalance()
  }

  /** 削除済みの取引を復元する */
  async function restoreTransactionById(id: string): Promise<TransactionResponse> {
    const restored = await restoreTransaction(getAccountId(), id)
    await fetchBalance()
    changeRevision.value++
    return restored
  }

  /** 取引をキャンセルする */
  async function cancelTransactionById(id: string): Promise<TransactionResponse> {
    const updated = await cancelTransaction(getAccountId(), id)
    const idx = transactions.value.findIndex((t) => t.id === id)
    if (idx !== -1) transactions.value[idx] = updated
    await fetchBalance()
    return updated
  }

  /** 取引のキャンセルを取り消す */
  async function uncancelTransactionById(id: string): Promise<TransactionResponse> {
    const updated = await uncancelTransaction(getAccountId(), id)
    const idx = transactions.value.findIndex((t) => t.id === id)
    if (idx !== -1) transactions.value[idx] = updated
    await fetchBalance()
    return updated
  }

  /** 当月の YYYY-MM 形式の文字列を返す */
  function getCurrentMonthStr(): string {
    const now = new Date()
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
  }

  /** 口座切り替え時にキャッシュを無効化する */
  function invalidate(): void {
    transactions.value = []
    settlementItems.value = []
    balance.value = null
    monthlySummary.value = null
    monthStartBalance.value = 0
    currentMonth.value = ''
    error.value = null
  }

  return {
    transactions,
    settlementItems,
    balance,
    monthlySummary,
    monthStartBalance,
    currentMonth,
    viewMode,
    isLoading,
    error,
    changeRevision,
    fetchByDate,
    fetchBySettlement,
    fetchBalance,
    fetchMonthlySummary,
    addTransaction,
    editTransaction,
    removeTransaction,
    restoreTransactionById,
    cancelTransactionById,
    uncancelTransactionById,
    getCurrentMonthStr,
    invalidate,
  }
})
