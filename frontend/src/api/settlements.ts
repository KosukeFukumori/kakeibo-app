/** カード決済サイクル API */

import { apiClient } from './client'
import type { SettlementGroup } from '@/types'

/** カード決済サイクル一覧を取得する */
export async function listSettlements(
  accountId: string,
  params?: {
    card_id?: string
    month?: string
    reconciled?: boolean
  },
): Promise<SettlementGroup[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/settlements`, { params })
  return res.data
}

/** 取引日と支払い方法から引き落とし月・引き落とし日を算出する */
export async function calculateSettlement(
  accountId: string,
  params: {
    transaction_date: string
    payment_method_id: string
  },
): Promise<{ settlement_month: string | null; settlement_date: string | null }> {
  const res = await apiClient.get(`/api/accounts/${accountId}/settlements/calculate`, { params })
  return res.data
}
