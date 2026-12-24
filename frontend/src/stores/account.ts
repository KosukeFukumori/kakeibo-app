/** 口座管理ストア */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import {
  createAccount,
  deleteAccount,
  listAccounts,
  updateAccount,
} from '@/api/accounts'
import type { AccountCreate, AccountResponse, AccountUpdate } from '@/types'

export const useAccountStore = defineStore('account', () => {
  const accounts = ref<AccountResponse[]>([])
  const currentAccountId = ref<string | null>(null)
  const isLoaded = ref(false)

  const currentAccount = computed(() =>
    accounts.value.find((a) => a.id === currentAccountId.value) ?? null,
  )

  /** 口座一覧を取得し、選択口座を初期化する */
  async function fetchAccounts(): Promise<void> {
    accounts.value = await listAccounts()
    isLoaded.value = true

    // currentAccountId が未設定か、一覧に存在しない場合は先頭口座を選択
    const saved = localStorage.getItem('currentAccountId')
    if (saved && accounts.value.some((a) => a.id === saved)) {
      currentAccountId.value = saved
    } else if (accounts.value.length > 0) {
      currentAccountId.value = accounts.value[0]!.id
      localStorage.setItem('currentAccountId', accounts.value[0]!.id)
    }
  }

  /** 選択口座を切り替える */
  function selectAccount(accountId: string): void {
    currentAccountId.value = accountId
    localStorage.setItem('currentAccountId', accountId)
  }

  /** 口座を作成する */
  async function addAccount(data: AccountCreate): Promise<AccountResponse> {
    const created = await createAccount(data)
    accounts.value.push(created)
    accounts.value.sort((a, b) => a.sort_order - b.sort_order)
    return created
  }

  /** 口座を更新する */
  async function editAccount(id: string, data: AccountUpdate): Promise<AccountResponse> {
    const updated = await updateAccount(id, data)
    const idx = accounts.value.findIndex((a) => a.id === id)
    if (idx !== -1) accounts.value[idx] = updated
    return updated
  }

  /** 口座を削除する */
  async function removeAccount(id: string): Promise<void> {
    await deleteAccount(id)
    accounts.value = accounts.value.filter((a) => a.id !== id)
    // 削除した口座が選択中の場合は先頭を選択
    if (currentAccountId.value === id) {
      currentAccountId.value = accounts.value[0]?.id ?? null
      if (currentAccountId.value) {
        localStorage.setItem('currentAccountId', currentAccountId.value)
      } else {
        localStorage.removeItem('currentAccountId')
      }
      // 口座切り替えが発生したのでマスター・取引キャッシュを無効化
      const { useMasterStore } = await import('@/stores/master')
      const { useTransactionStore } = await import('@/stores/transactions')
      useMasterStore().invalidate()
      useTransactionStore().invalidate()
    }
  }

  /** ストアをリセットする（ログアウト用） */
  function reset(): void {
    accounts.value = []
    currentAccountId.value = null
    isLoaded.value = false
    localStorage.removeItem('currentAccountId')
  }

  return {
    accounts,
    currentAccountId,
    currentAccount,
    isLoaded,
    fetchAccounts,
    selectAccount,
    addAccount,
    editAccount,
    removeAccount,
    reset,
  }
})
