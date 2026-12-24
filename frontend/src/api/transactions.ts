/** 取引 API */

import { apiClient } from './client'
import type {
  SettlementPeriodResponse,
  SettlementReorderRequest,
  SettlementViewItem,
  TransactionCreate,
  TransactionReorderRequest,
  TransactionResponse,
  TransactionUpdate,
} from '@/types'

/**
 * 月別取引一覧を取得する
 * @param month YYYY-MM 形式
 * @param view 'transaction_date' または 'settlement'
 */
export async function listTransactions(
  month: string,
  view: 'transaction_date' | 'settlement',
): Promise<TransactionResponse[] | SettlementViewItem[]> {
  const res = await apiClient.get('/api/transactions', {
    params: { month, view },
  })
  return res.data
}

/** 利用日ベースの取引一覧 */
export async function listTransactionsByDate(
  accountId: string,
  month: string,
): Promise<TransactionResponse[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/transactions`, {
    params: { month, view: 'transaction_date' },
  })
  return res.data
}

/** 口座変動ベースの取引一覧 */
export async function listTransactionsBySettlement(
  accountId: string,
  month: string,
): Promise<SettlementViewItem[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/transactions`, {
    params: { month, view: 'settlement' },
  })
  return res.data
}

/** 取引検索（全期間横断） */
export async function searchTransactions(
  accountId: string,
  params: {
    q?: string
    amount_min?: number
    amount_max?: number
    type?: 'income' | 'expense'
    category_id?: string
    payment_method_id?: string
    status?: 'pending' | 'confirmed'
    limit?: number
  },
): Promise<TransactionResponse[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/transactions/search`, { params })
  return res.data
}

export async function searchTransactionsSemantic(
  accountId: string,
  q: string,
  limit = 50,
  threshold?: number,
): Promise<TransactionResponse[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/transactions/search/semantic`, {
    params: { q, limit, ...(threshold !== undefined ? { threshold } : {}) },
  })
  return res.data
}

/** 最近よく使われた支払い方法・カテゴリの上位3件を取得する */
export async function getFrequentlyUsed(
  accountId: string,
): Promise<{ payment_method_ids: string[]; category_ids: string[] }> {
  const res = await apiClient.get(`/api/accounts/${accountId}/transactions/frequently-used`)
  return res.data
}

/** 内容の部分一致でユニークな description を頻度順に返す */
export async function descriptionCompletions(
  accountId: string,
  q: string,
  signal?: AbortSignal,
): Promise<string[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/transactions/description-completions`, {
    params: { q },
    signal,
  })
  return res.data
}

/** 最近更新された取引一覧 */
export async function listRecentTransactions(
  accountId: string,
  limit: number = 20,
  includeDeleted: boolean = false,
  offset: number = 0,
): Promise<TransactionResponse[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/transactions/recent`, {
    params: { limit, include_deleted: includeDeleted, offset },
  })
  return res.data
}

/** 論理削除された取引を復元する */
export async function restoreTransaction(
  accountId: string,
  id: string,
): Promise<TransactionResponse> {
  const res = await apiClient.post(`/api/accounts/${accountId}/transactions/${id}/restore`)
  return res.data
}

/** 未確認（pending）の取引をすべて取得する */
export async function listPendingTransactions(
  accountId: string,
): Promise<TransactionResponse[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/transactions/pending`)
  return res.data
}

/** ID指定で取引を1件取得する */
export async function getTransactionById(
  accountId: string,
  id: string,
): Promise<TransactionResponse> {
  const res = await apiClient.get(`/api/accounts/${accountId}/transactions/${id}`)
  return res.data
}

/** 取引を作成する */
export async function createTransaction(
  accountId: string,
  data: TransactionCreate,
): Promise<TransactionResponse> {
  const res = await apiClient.post(`/api/accounts/${accountId}/transactions`, data)
  return res.data
}

/** 取引を更新する */
export async function updateTransaction(
  accountId: string,
  id: string,
  data: TransactionUpdate,
): Promise<TransactionResponse> {
  const res = await apiClient.put(`/api/accounts/${accountId}/transactions/${id}`, data)
  return res.data
}

/** 取引を削除する */
export async function deleteTransaction(accountId: string, id: string): Promise<void> {
  await apiClient.delete(`/api/accounts/${accountId}/transactions/${id}`)
}

/** 取引をキャンセルする（一覧に残るが残高計算から除外） */
export async function cancelTransaction(accountId: string, id: string): Promise<TransactionResponse> {
  const res = await apiClient.post(`/api/accounts/${accountId}/transactions/${id}/cancel`)
  return res.data
}

/** 取引のキャンセルを取り消す */
export async function uncancelTransaction(accountId: string, id: string): Promise<TransactionResponse> {
  const res = await apiClient.post(`/api/accounts/${accountId}/transactions/${id}/uncancel`)
  return res.data
}

/** 同一日付内の取引並び替え（利用日ベース） */
export async function reorderTransactions(
  accountId: string,
  data: TransactionReorderRequest,
): Promise<void> {
  await apiClient.patch(`/api/accounts/${accountId}/transactions/reorder`, data)
}

/** 口座変動ベースの同一日付内の並び替え */
export async function reorderSettlementTransactions(
  accountId: string,
  data: SettlementReorderRequest,
): Promise<void> {
  await apiClient.patch(`/api/accounts/${accountId}/transactions/reorder-settlement`, data)
}

/** 引き落とし期間を部分更新する（引き落とし日 / 照合済みフラグ） */
export async function updateSettlementPeriod(
  accountId: string,
  settlementPeriodId: string,
  data: { settlement_date?: string; reconciled?: boolean },
): Promise<SettlementPeriodResponse> {
  const res = await apiClient.patch(
    `/api/accounts/${accountId}/transactions/settlement-periods/${settlementPeriodId}`,
    data,
  )
  return res.data
}

/** カテゴリ・支払方法の自動推測結果（1件） */
export interface SuggestResultItem {
  category_id: string | null
  category_name: string | null
  payment_method_id: string | null
  payment_method_name: string | null
  confidence: 'high' | 'medium' | 'low'
  source: 'text_match' | 'embedding' | 'llm' | 'none'
}

/** カテゴリ・支払方法の自動推測レスポンス */
export interface SuggestResponse {
  results: SuggestResultItem[]
}

/** description に基づいてカテゴリ・支払方法を推測する */
export async function suggestCategory(
  accountId: string,
  description: string,
  type: 'income' | 'expense',
  signal?: AbortSignal,
  mode: 'all' | 'text_and_embedding' | 'llm' = 'all',
): Promise<SuggestResultItem[]> {
  const res = await apiClient.post(
    `/api/accounts/${accountId}/transactions/suggest`,
    { description, type, mode },
    { signal },
  )
  return res.data.results
}
