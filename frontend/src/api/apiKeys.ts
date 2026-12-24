/** API キー管理 API */

import { apiClient } from './client'
import type { ApiKeyCreate, ApiKeyCreatedResponse, ApiKeyResponse, ApiKeyUpdate, ScopeInfo } from '@/types'

export async function fetchApiKeys(accountId: string): Promise<ApiKeyResponse[]> {
  const res = await apiClient.get<ApiKeyResponse[]>(`/api/accounts/${accountId}/api-keys`)
  return res.data
}

export async function createApiKey(accountId: string, data: ApiKeyCreate): Promise<ApiKeyCreatedResponse> {
  const res = await apiClient.post<ApiKeyCreatedResponse>(`/api/accounts/${accountId}/api-keys`, data)
  return res.data
}

export async function updateApiKey(accountId: string, keyId: string, data: ApiKeyUpdate): Promise<ApiKeyResponse> {
  const res = await apiClient.patch<ApiKeyResponse>(`/api/accounts/${accountId}/api-keys/${keyId}`, data)
  return res.data
}

export async function deleteApiKey(accountId: string, keyId: string): Promise<void> {
  await apiClient.delete(`/api/accounts/${accountId}/api-keys/${keyId}`)
}

export async function fetchScopes(): Promise<ScopeInfo[]> {
  const res = await apiClient.get<ScopeInfo[]>('/api/scopes')
  return res.data
}
