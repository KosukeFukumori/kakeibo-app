/** カテゴリ API */

import { apiClient } from './client'
import type { CategoryCreate, CategoryResponse, CategoryUpdate } from '@/types'

/** カテゴリ一覧を取得する */
export async function listCategories(accountId: string): Promise<CategoryResponse[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/categories`)
  return res.data
}

/** カテゴリを作成する */
export async function createCategory(
  accountId: string,
  data: CategoryCreate,
): Promise<CategoryResponse> {
  const res = await apiClient.post(`/api/accounts/${accountId}/categories`, data)
  return res.data
}

/** カテゴリを更新する */
export async function updateCategory(
  accountId: string,
  id: string,
  data: CategoryUpdate,
): Promise<CategoryResponse> {
  const res = await apiClient.put(`/api/accounts/${accountId}/categories/${id}`, data)
  return res.data
}

/** カテゴリを削除する */
export async function deleteCategory(accountId: string, id: string): Promise<void> {
  await apiClient.delete(`/api/accounts/${accountId}/categories/${id}`)
}

/** カテゴリの表示順を更新する */
export async function reorderCategories(
  accountId: string,
  ordered_ids: string[],
): Promise<void> {
  await apiClient.patch(`/api/accounts/${accountId}/categories/reorder`, { ordered_ids })
}
