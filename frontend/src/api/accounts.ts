/** 口座 API */

import { apiClient } from './client'
import type {
  AccountCreate,
  AccountResponse,
  AccountUpdate,
  AccountUserResponse,
  AddUserToAccountRequest,
} from '@/types'

/** 口座一覧を取得する */
export async function listAccounts(): Promise<AccountResponse[]> {
  const res = await apiClient.get('/api/accounts')
  return res.data
}

/** 口座を作成する */
export async function createAccount(data: AccountCreate): Promise<AccountResponse> {
  const res = await apiClient.post('/api/accounts', data)
  return res.data
}

/** 口座を取得する */
export async function getAccount(accountId: string): Promise<AccountResponse> {
  const res = await apiClient.get(`/api/accounts/${accountId}`)
  return res.data
}

/** 口座を更新する */
export async function updateAccount(
  accountId: string,
  data: AccountUpdate,
): Promise<AccountResponse> {
  const res = await apiClient.put(`/api/accounts/${accountId}`, data)
  return res.data
}

/** 口座を削除する */
export async function deleteAccount(accountId: string): Promise<void> {
  await apiClient.delete(`/api/accounts/${accountId}`)
}

/** 口座のユーザー一覧を取得する */
export async function listAccountUsers(accountId: string): Promise<AccountUserResponse[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/users`)
  return res.data
}

/** 口座にユーザーを追加する */
export async function addUserToAccount(
  accountId: string,
  data: AddUserToAccountRequest,
): Promise<AccountUserResponse> {
  const res = await apiClient.post(`/api/accounts/${accountId}/users`, data)
  return res.data
}

/** 口座からユーザーを削除する */
export async function removeUserFromAccount(
  accountId: string,
  userId: string,
): Promise<void> {
  await apiClient.delete(`/api/accounts/${accountId}/users/${userId}`)
}
