/** アプリ設定 API（管理者専用） */

import { apiClient } from './client'

export interface AppSettingItem {
  key: string
  value: string
}

interface AppSettingsResponse {
  items: AppSettingItem[]
}

/** アプリ設定一覧を取得 */
export async function getAppSettings(): Promise<AppSettingItem[]> {
  const res = await apiClient.get<AppSettingsResponse>('/api/app-settings')
  return res.data.items
}

/** アプリ設定を更新（upsert） */
export async function updateAppSetting(
  key: string,
  value: string,
): Promise<AppSettingItem> {
  const res = await apiClient.put<AppSettingItem>(`/api/app-settings/${key}`, { value })
  return res.data
}

/** AI明細パーサーのデフォルトプロンプトを取得 */
export async function getDefaultPrompt(): Promise<string> {
  const res = await apiClient.get<AppSettingItem>('/api/app-settings/default-prompt')
  return res.data.value
}

/** カテゴリサジェスチョン用LLMのデフォルトプロンプトを取得 */
export async function getDefaultSuggestPrompt(): Promise<string> {
  const res = await apiClient.get<AppSettingItem>('/api/app-settings/default-suggest-prompt')
  return res.data.value
}

/** レシートOCRのデフォルトプロンプトを取得 */
export async function getDefaultReceiptPrompt(): Promise<string> {
  const res = await apiClient.get<AppSettingItem>('/api/app-settings/default-receipt-prompt')
  return res.data.value
}

/** レシートスキャン（取引登録前）のデフォルトプロンプトを取得 */
export async function getDefaultReceiptScanPrompt(): Promise<string> {
  const res = await apiClient.get<AppSettingItem>('/api/app-settings/default-receipt-scan-prompt')
  return res.data.value
}

export interface RebuildStateEvent {
  type: 'idle' | 'running' | 'done' | 'canceled' | 'error'
  current: number
  total: number
  processed: number
  errors: number
  last_error: string
}

/** 全取引の Embedding 再構築をバックグラウンドで開始する（即時リターン） */
export async function startRebuildEmbeddings(accountId: string): Promise<void> {
  const res = await apiClient.post<{ status: string }>(
    `/api/accounts/${accountId}/transactions/rebuild-embeddings/start`,
  )
  if (res.data.status !== 'started') {
    throw new Error('再構築の開始に失敗しました')
  }
}

/** 進行中の Embedding 再構築を中断する */
export async function stopRebuildEmbeddings(accountId: string): Promise<void> {
  await apiClient.post(`/api/accounts/${accountId}/transactions/rebuild-embeddings/stop`)
}

/** 商品名 Embedding 再構築をバックグラウンドで開始する */
export async function startRebuildDescriptionEmbeddings(accountId: string): Promise<void> {
  const res = await apiClient.post<{ status: string }>(
    `/api/accounts/${accountId}/transactions/rebuild-description-embeddings/start`,
  )
  if (res.data.status !== 'started') {
    throw new Error('再構築の開始に失敗しました')
  }
}

/** 進行中の商品名 Embedding 再構築を中断する */
export async function stopRebuildDescriptionEmbeddings(accountId: string): Promise<void> {
  await apiClient.post(`/api/accounts/${accountId}/transactions/rebuild-description-embeddings/stop`)
}

/** 商品名 Embedding 再構築の進捗を SSE でストリーミングする */
export async function streamDescRebuildProgress(
  accountId: string,
  onEvent: (event: RebuildStateEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const token = localStorage.getItem('access_token')
  const baseUrl = (import.meta.env.VITE_API_BASE_URL as string) || ''

  const response = await fetch(
    `${baseUrl}/api/accounts/${accountId}/transactions/rebuild-description-embeddings/progress`,
    {
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      signal,
    },
  )

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }))
    throw new Error(errorData.detail || `HTTP ${response.status}`)
  }

  const reader = response.body!.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  for (;;) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })

    const parts = buffer.split('\n')
    buffer = parts.pop() ?? ''

    let eventType = ''
    for (const line of parts) {
      if (line.startsWith('event: ')) {
        eventType = line.slice(7).trim()
      } else if (line.startsWith('data: ')) {
        const payload = JSON.parse(line.slice(6))
        onEvent({ type: eventType as RebuildStateEvent['type'], ...payload })
        eventType = ''
      }
    }
  }
}

/** Embedding 再構築の進捗を SSE でストリーミングする */
export async function streamRebuildProgress(
  accountId: string,
  onEvent: (event: RebuildStateEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const token = localStorage.getItem('access_token')
  const baseUrl = (import.meta.env.VITE_API_BASE_URL as string) || ''

  const response = await fetch(
    `${baseUrl}/api/accounts/${accountId}/transactions/rebuild-embeddings/progress`,
    {
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      signal,
    },
  )

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }))
    throw new Error(errorData.detail || `HTTP ${response.status}`)
  }

  const reader = response.body!.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  for (;;) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })

    const parts = buffer.split('\n')
    buffer = parts.pop() ?? ''

    let eventType = ''
    for (const line of parts) {
      if (line.startsWith('event: ')) {
        eventType = line.slice(7).trim()
      } else if (line.startsWith('data: ')) {
        const payload = JSON.parse(line.slice(6))
        onEvent({ type: eventType as RebuildStateEvent['type'], ...payload })
        eventType = ''
      }
    }
  }
}

