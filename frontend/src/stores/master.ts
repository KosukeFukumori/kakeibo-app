/** カテゴリ・支払い方法などのマスターデータ管理ストア */

import { defineStore } from 'pinia'
import { ref } from 'vue'
import {
  createCategory,
  deleteCategory,
  listCategories,
  reorderCategories,
  updateCategory,
} from '@/api/categories'
import {
  createPaymentMethod,
  deletePaymentMethod,
  listPaymentMethods,
  reorderPaymentMethods,
  updatePaymentMethod,
} from '@/api/paymentMethods'
import { useAccountStore } from '@/stores/account'
import type {
  CategoryCreate,
  CategoryResponse,
  CategoryUpdate,
  PaymentMethodCreate,
  PaymentMethodResponse,
  PaymentMethodUpdate,
} from '@/types'

export const useMasterStore = defineStore('master', () => {
  const categories = ref<CategoryResponse[]>([])
  const paymentMethods = ref<PaymentMethodResponse[]>([])
  const isLoaded = ref(false)
  const loadedAccountId = ref<string | null>(null)

  function getAccountId(): string {
    const accountStore = useAccountStore()
    if (!accountStore.currentAccountId) throw new Error('口座が選択されていません')
    return accountStore.currentAccountId
  }

  /** マスターデータを一括取得する */
  async function fetchAll(): Promise<void> {
    const accountId = getAccountId()
    const [cats, methods] = await Promise.all([
      listCategories(accountId),
      listPaymentMethods(accountId),
    ])
    categories.value = cats
    paymentMethods.value = methods
    isLoaded.value = true
    loadedAccountId.value = accountId
  }

  /** 口座切り替え時にキャッシュを無効化する */
  function invalidate(): void {
    categories.value = []
    paymentMethods.value = []
    isLoaded.value = false
    loadedAccountId.value = null
  }

  // カテゴリ CRUD
  async function addCategory(data: CategoryCreate): Promise<CategoryResponse> {
    const created = await createCategory(getAccountId(), data)
    categories.value.push(created)
    categories.value.sort((a, b) => a.sort_order - b.sort_order)
    return created
  }

  async function editCategory(id: string, data: CategoryUpdate): Promise<CategoryResponse> {
    const updated = await updateCategory(getAccountId(), id, data)
    const idx = categories.value.findIndex((c) => c.id === id)
    if (idx !== -1) categories.value[idx] = updated
    return updated
  }

  async function removeCategory(id: string): Promise<void> {
    await deleteCategory(getAccountId(), id)
    categories.value = categories.value.filter((c) => c.id !== id)
  }

  async function reorderCategoriesList(orderedIds: string[]): Promise<void> {
    await reorderCategories(getAccountId(), orderedIds)
    const map = new Map(categories.value.map((c) => [c.id, c]))
    categories.value = orderedIds.map((id, i) => ({ ...map.get(id)!, sort_order: i }))
  }

  // 支払い方法 CRUD
  async function addPaymentMethod(data: PaymentMethodCreate): Promise<PaymentMethodResponse> {
    const created = await createPaymentMethod(getAccountId(), data)
    paymentMethods.value.push(created)
    paymentMethods.value.sort((a, b) => a.sort_order - b.sort_order)
    return created
  }

  async function editPaymentMethod(
    id: string,
    data: PaymentMethodUpdate,
  ): Promise<PaymentMethodResponse> {
    const updated = await updatePaymentMethod(getAccountId(), id, data)
    const idx = paymentMethods.value.findIndex((m) => m.id === id)
    if (idx !== -1) paymentMethods.value[idx] = updated
    return updated
  }

  async function removePaymentMethod(id: string): Promise<void> {
    await deletePaymentMethod(getAccountId(), id)
    paymentMethods.value = paymentMethods.value.filter((m) => m.id !== id)
  }

  async function reorderPaymentMethodsList(orderedIds: string[]): Promise<void> {
    await reorderPaymentMethods(getAccountId(), orderedIds)
    const map = new Map(paymentMethods.value.map((m) => [m.id, m]))
    paymentMethods.value = orderedIds.map((id, i) => ({ ...map.get(id)!, sort_order: i }))
  }

  return {
    categories,
    paymentMethods,
    isLoaded,
    loadedAccountId,
    fetchAll,
    invalidate,
    addCategory,
    editCategory,
    removeCategory,
    reorderCategoriesList,
    addPaymentMethod,
    editPaymentMethod,
    removePaymentMethod,
    reorderPaymentMethodsList,
  }
})
