/** 認証 API */

import { apiClient } from './client'
import type { LoginRequest, LogoutRequest, SetupRequest, TokenResponse } from '@/types'

/** 初回セットアップ */
export async function setup(data: SetupRequest): Promise<{ message: string; user_id: string }> {
  const res = await apiClient.post('/api/auth/setup', data)
  return res.data
}

/** ログイン */
export async function login(data: LoginRequest): Promise<TokenResponse> {
  const res = await apiClient.post('/api/auth/login', data)
  return res.data
}

/** ログアウト */
export async function logout(data: LogoutRequest): Promise<void> {
  await apiClient.post('/api/auth/logout', data)
}

/** セットアップ済みかチェック（ユーザーが存在するか） */
export async function checkSetupStatus(): Promise<boolean> {
  try {
    // セットアップ済みなら /api/auth/setup に POST して 409 が返る
    // 未セットアップなら 201 が返る（ダミーリクエストは送らずステータスを確認する別の方法を取る）
    // バックエンドに /api/auth/status などがないため、
    // ログイン画面でエラーコードを見て判定する
    return true
  } catch {
    return false
  }
}
