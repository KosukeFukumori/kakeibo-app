/** 月次取引 API */

import { apiClient } from './client'
import type {
  RecurringTransactionCreate,
  RecurringTransactionResponse,
  RecurringTransactionUpdate,
} from '@/types'

/** 月次取引一覧を取得する */
export async function listRecurring(
  accountId: string,
): Promise<RecurringTransactionResponse[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/recurring`)
  return res.data
}

/** 月次取引を作成する */
export async function createRecurring(
  accountId: string,
  data: RecurringTransactionCreate,
): Promise<RecurringTransactionResponse> {
  const res = await apiClient.post(`/api/accounts/${accountId}/recurring`, data)
  return res.data
}

/** 月次取引を更新する */
export async function updateRecurring(
  accountId: string,
  id: string,
  data: RecurringTransactionUpdate,
): Promise<RecurringTransactionResponse> {
  const res = await apiClient.put(`/api/accounts/${accountId}/recurring/${id}`, data)
  return res.data
}

/** 月次取引を削除する */
export async function deleteRecurring(accountId: string, id: string): Promise<void> {
  await apiClient.delete(`/api/accounts/${accountId}/recurring/${id}`)
}
