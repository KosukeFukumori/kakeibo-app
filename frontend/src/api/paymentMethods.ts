/** 支払い方法 API */

import { apiClient } from './client'
import type { PaymentMethodCreate, PaymentMethodResponse, PaymentMethodUpdate } from '@/types'

/** 支払い方法一覧を取得する */
export async function listPaymentMethods(accountId: string): Promise<PaymentMethodResponse[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/payment-methods`)
  return res.data
}

/** 支払い方法を作成する */
export async function createPaymentMethod(
  accountId: string,
  data: PaymentMethodCreate,
): Promise<PaymentMethodResponse> {
  const res = await apiClient.post(`/api/accounts/${accountId}/payment-methods`, data)
  return res.data
}

/** 支払い方法を更新する */
export async function updatePaymentMethod(
  accountId: string,
  id: string,
  data: PaymentMethodUpdate,
): Promise<PaymentMethodResponse> {
  const res = await apiClient.put(`/api/accounts/${accountId}/payment-methods/${id}`, data)
  return res.data
}

/** 支払い方法を削除する */
export async function deletePaymentMethod(accountId: string, id: string): Promise<void> {
  await apiClient.delete(`/api/accounts/${accountId}/payment-methods/${id}`)
}

/** 支払い方法の表示順を更新する */
export async function reorderPaymentMethods(
  accountId: string,
  ordered_ids: string[],
): Promise<void> {
  await apiClient.patch(`/api/accounts/${accountId}/payment-methods/reorder`, { ordered_ids })
}
