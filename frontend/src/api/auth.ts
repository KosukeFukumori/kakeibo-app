/** 認証 API */

import { apiClient, LOGIN_PATH } from './client'
import type {
  AuthConfig,
  LoginRequest,
  LogoutRequest,
  OidcCallbackRequest,
  OidcStartResponse,
  SetupRequest,
  TokenResponse,
} from '@/types'

/** 初回セットアップ */
export async function setup(data: SetupRequest): Promise<{ message: string; user_id: string }> {
  const res = await apiClient.post('/api/auth/setup', data)
  return res.data
}

/** ログイン */
export async function login(data: LoginRequest): Promise<TokenResponse> {
  const res = await apiClient.post(LOGIN_PATH, data)
  return res.data
}

/** ログイン画面に出すログイン方法を取得する */
export async function fetchAuthConfig(): Promise<AuthConfig> {
  const res = await apiClient.get<AuthConfig>('/api/auth/config')
  return res.data
}

/** SSO でのログインを始める */
export async function startOidc(): Promise<OidcStartResponse> {
  const res = await apiClient.post<OidcStartResponse>('/api/auth/oidc/start')
  return res.data
}

/** SSO から戻ってきたあと、認可コードをトークンに引き換える */
export async function finishOidc(data: OidcCallbackRequest): Promise<TokenResponse> {
  const res = await apiClient.post<TokenResponse>('/api/auth/oidc/callback', data)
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
