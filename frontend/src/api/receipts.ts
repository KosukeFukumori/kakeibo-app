/** レシート API */

import { apiClient } from './client'
import type {
  ReceiptImageResponse,
  ReceiptItemListEntry,
  ReceiptQuickScanResponse,
} from '@/types'

/** レシート画像をアップロードし OCR をバックグラウンドで開始する */
export async function uploadReceipt(
  accountId: string,
  transactionId: string,
  file: File,
): Promise<ReceiptImageResponse> {
  const formData = new FormData()
  formData.append('file', file)
  const res = await apiClient.post<ReceiptImageResponse>(
    `/api/accounts/${accountId}/receipts/transactions/${transactionId}/receipt`,
    formData,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  )
  return res.data
}

/** 取引に紐づくレシート情報を取得する */
export async function getReceipt(
  accountId: string,
  transactionId: string,
): Promise<ReceiptImageResponse> {
  const res = await apiClient.get<ReceiptImageResponse>(
    `/api/accounts/${accountId}/receipts/transactions/${transactionId}/receipt`,
  )
  return res.data
}

/** レシート画像ファイルの URL を返す */
export function getReceiptImageUrl(
  accountId: string,
  transactionId: string,
  thumbnail = false,
): string {
  const baseUrl = (import.meta.env.VITE_API_BASE_URL as string) || ''
  const base = `${baseUrl}/api/accounts/${accountId}/receipts/transactions/${transactionId}/receipt/image`
  return thumbnail ? `${base}?thumbnail=true` : base
}

/** レシートを削除する */
export async function deleteReceipt(
  accountId: string,
  transactionId: string,
): Promise<void> {
  await apiClient.delete(
    `/api/accounts/${accountId}/receipts/transactions/${transactionId}/receipt`,
  )
}

/** レシートを再解析する */
export async function reparseReceipt(
  accountId: string,
  transactionId: string,
): Promise<ReceiptImageResponse> {
  const res = await apiClient.post<ReceiptImageResponse>(
    `/api/accounts/${accountId}/receipts/transactions/${transactionId}/receipt/reparse`,
  )
  return res.data
}

/** レシートをクイックスキャンし金額・店名・日付を返す（DB保存なし・取引登録前の自動入力用） */
export async function quickScanReceipt(
  accountId: string,
  file: File,
): Promise<ReceiptQuickScanResponse> {
  const formData = new FormData()
  formData.append('file', file)
  const res = await apiClient.post<ReceiptQuickScanResponse>(
    `/api/accounts/${accountId}/receipts/quick-scan`,
    formData,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  )
  return res.data
}

export interface RegenThumbnailsStatus {
  status: 'idle' | 'running' | 'done'
  done: number
  total: number
}

/** サムネイル一括再生成を開始する（全口座対象・管理者専用） */
export async function startRegenerateThumbnails(): Promise<void> {
  await apiClient.post(`/api/admin/receipts/regenerate-thumbnails`)
}

/** サムネイル再生成の進捗を取得する（管理者専用） */
export async function getRegenerateThumbnailsStatus(): Promise<RegenThumbnailsStatus> {
  const res = await apiClient.get<RegenThumbnailsStatus>(
    `/api/admin/receipts/regenerate-thumbnails/status`,
  )
  return res.data
}

/** レシートアイテム一覧を取得する（ページネーション対応） */
export async function listReceiptItems(
  accountId: string,
  params?: { offset?: number; limit?: number },
): Promise<ReceiptItemListEntry[]> {
  const res = await apiClient.get<ReceiptItemListEntry[]>(
    `/api/accounts/${accountId}/receipts/receipt-items`,
    { params: { offset: params?.offset ?? 0, limit: params?.limit ?? 20 } },
  )
  return res.data
}

/** レシートアイテムを商品名で検索する（テキスト + ベクター検索） */
export async function searchReceiptItems(
  accountId: string,
  params: { q: string; limit?: number; use_vector?: boolean },
): Promise<ReceiptItemListEntry[]> {
  const res = await apiClient.get<ReceiptItemListEntry[]>(
    `/api/accounts/${accountId}/receipts/receipt-items/search`,
    { params: { q: params.q, limit: params.limit ?? 50, use_vector: params.use_vector ?? true } },
  )
  return res.data
}
