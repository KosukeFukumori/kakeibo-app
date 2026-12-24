/** PDF 取り込み API */

import { apiClient } from './client'
import type {
  PdfDuplicateCheckItem,
  PdfDuplicateCheckResponse,
  PdfDuplicateCheckResult,
  PdfImportConfirmRequest,
  PdfImportConfirmResponse,
  PdfImportParseResponse,
} from '@/types'

/**
 * 選択した明細を一括登録する
 */
export async function confirmImport(
  accountId: string,
  request: PdfImportConfirmRequest,
): Promise<PdfImportConfirmResponse> {
  const res = await apiClient.post(`/api/accounts/${accountId}/pdf-import/confirm`, request)
  return res.data
}

/**
 * AI（OpenAI）を使って明細 PDF を解析して明細一覧と重複候補を返す
 */
export async function aiParsePdf(
  accountId: string,
  file: File,
  paymentMethodId: string,
): Promise<PdfImportParseResponse> {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('payment_method_id', paymentMethodId)

  const res = await apiClient.post(`/api/accounts/${accountId}/pdf-import/ai-parse`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return res.data
}

/**
 * AI（OpenAI）で明細をストリーミング解析する（SSE）
 */
export async function aiParsePdfStream(
  accountId: string,
  file: File,
  paymentMethodId: string,
  onDelta: (text: string) => void,
): Promise<PdfImportParseResponse> {
  const formData = new FormData()
  formData.append('file', file)
  if (paymentMethodId) {
    formData.append('payment_method_id', paymentMethodId)
  }

  const token = localStorage.getItem('access_token')
  const baseUrl = import.meta.env.VITE_API_BASE_URL || ''

  const response = await fetch(
    `${baseUrl}/api/accounts/${accountId}/pdf-import/ai-parse-stream`,
    {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: formData,
    },
  )

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }))
    const detail = Array.isArray(errorData.detail)
      ? errorData.detail.map((e: { msg?: string }) => e.msg ?? JSON.stringify(e)).join('; ')
      : (errorData.detail || `HTTP ${response.status}`)
    throw new Error(detail)
  }

  const reader = response.body!.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let result: PdfImportParseResponse | null = null
  let errorDetail: string | null = null

  for (;;) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })

    // SSE メッセージを行単位で処理
    const parts = buffer.split('\n')
    buffer = parts.pop() ?? ''

    let eventType = ''
    for (const line of parts) {
      if (line.startsWith('event: ')) {
        eventType = line.slice(7).trim()
      } else if (line.startsWith('data: ')) {
        const payload = JSON.parse(line.slice(6))
        if (eventType === 'delta') {
          onDelta(payload.text)
        } else if (eventType === 'done') {
          result = payload as PdfImportParseResponse
        } else if (eventType === 'error') {
          errorDetail = payload.detail
        }
        eventType = ''
      }
    }
  }

  if (errorDetail) {
    throw new Error(errorDetail)
  }
  if (!result) {
    throw new Error('ストリーミング解析の結果が取得できませんでした')
  }
  return result
}

/**
 * カードを解析後に選択した場合など、重複チェックが未実施の明細に対して再チェックする
 */
export async function checkDuplicates(
  accountId: string,
  items: PdfDuplicateCheckItem[],
  paymentMethodId: string,
): Promise<PdfDuplicateCheckResult[]> {
  const res = await apiClient.post<PdfDuplicateCheckResponse>(
    `/api/accounts/${accountId}/pdf-import/check-duplicates`,
    { items, payment_method_id: paymentMethodId },
  )
  return res.data.results
}
