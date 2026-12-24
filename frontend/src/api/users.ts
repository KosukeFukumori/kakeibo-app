/** ユーザー管理 API（管理者専用） */

import { apiClient } from './client'
import type { LdapUsersResponse, UserCreate, UserResponse, UserUpdate } from '@/types'

export async function fetchUsers(): Promise<UserResponse[]> {
  const res = await apiClient.get<UserResponse[]>('/api/users')
  return res.data
}

export async function createUser(data: UserCreate): Promise<UserResponse> {
  const res = await apiClient.post<UserResponse>('/api/users', data)
  return res.data
}

export async function updateUser(userId: string, data: UserUpdate): Promise<UserResponse> {
  const res = await apiClient.patch<UserResponse>(`/api/users/${userId}`, data)
  return res.data
}

export async function deleteUser(userId: string): Promise<void> {
  await apiClient.delete(`/api/users/${userId}`)
}

export async function fetchLdapUsers(): Promise<LdapUsersResponse> {
  const res = await apiClient.get<LdapUsersResponse>('/api/users/ldap')
  return res.data
}

/** ログインを許可する LDAP のユーザーを names の通りにする */
export async function saveLdapUsers(names: string[]): Promise<LdapUsersResponse> {
  const res = await apiClient.put<LdapUsersResponse>('/api/users/ldap', { names })
  return res.data
}

/** LDAP のユーザーを、id とデータを保ったままローカルのユーザーに戻す */
export async function revertUserToLocal(userId: string, password: string): Promise<UserResponse> {
  const res = await apiClient.put<UserResponse>(`/api/users/${userId}/local-password`, { password })
  return res.data
}

export async function fetchMe(): Promise<UserResponse> {
  const res = await apiClient.get<UserResponse>('/api/auth/me')
  return res.data
}

export async function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<void> {
  await apiClient.put('/api/auth/me/password', {
    current_password: currentPassword,
    new_password: newPassword,
  })
}
