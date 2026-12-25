/** axios インスタンス + インターセプター（JWT 自動付与、リフレッシュ） */

import axios from 'axios'
import type { AxiosInstance, AxiosRequestConfig } from 'axios'

const BASE_URL = import.meta.env.VITE_API_BASE_URL || ''

// タブをまたいでリフレッシュを1つずつ実行するためのロック名（Web Locks API）
const REFRESH_LOCK_NAME = 'kakeibo-token-refresh'

export const LOGIN_PATH = '/api/auth/login'

export const apiClient: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  headers: { 'Content-Type': 'application/json' },
})

// このタブで実行中のリフレッシュ。同時に 401 を受けたリクエストはこれを待つ
let refreshPromise: Promise<string> | null = null

/** リクエストインターセプター: Authorization ヘッダーを付与 */
apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token')
  if (token) {
    config.headers = config.headers ?? {}
    config.headers['Authorization'] = `Bearer ${token}`
  }
  return config
})

/** レスポンスインターセプター: 401 時にトークンをリフレッシュ */
apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest: AxiosRequestConfig & { _retry?: boolean } = error.config

    if (error.response?.status !== 401 || originalRequest._retry) {
      return Promise.reject(error)
    }
    // ログインの 401 はパスワード違い。リフレッシュしようとすると画面が読み込み直され、エラーの表示が消えてしまう
    if (originalRequest.url === LOGIN_PATH) {
      return Promise.reject(error)
    }
    originalRequest._retry = true

    // このリクエストを送ったときのアクセストークン
    const sentToken = bearerToken(originalRequest)

    let accessToken: string
    try {
      accessToken = await refreshAccessToken(sentToken)
    } catch (refreshError) {
      if (isTemporaryFailure(refreshError)) {
        // 通信エラーやサーバーの一時的な不調では、トークンを残して次の操作でやり直せるようにする
        return Promise.reject(refreshError)
      }
      redirectToLogin()
      return Promise.reject(error)
    }

    if (originalRequest.headers) {
      originalRequest.headers['Authorization'] = `Bearer ${accessToken}`
    } else {
      originalRequest.headers = { Authorization: `Bearer ${accessToken}` }
    }
    return apiClient(originalRequest)
  },
)

/** 使えるアクセストークンを返す。必要ならリフレッシュする（このタブ内の同時呼び出しは1回にまとめる） */
function refreshAccessToken(sentToken: string | null): Promise<string> {
  if (!refreshPromise) {
    refreshPromise = withRefreshLock(() => refreshUnlessDoneElsewhere(sentToken)).finally(() => {
      refreshPromise = null
    })
  }
  return refreshPromise
}

/**
 * ロックを取った状態でリフレッシュする。
 * 待っている間に別のタブがトークンを更新していれば、そのアクセストークンを使い、自分ではリフレッシュしない。
 */
async function refreshUnlessDoneElsewhere(sentToken: string | null): Promise<string> {
  const current = localStorage.getItem('access_token')
  if (current && current !== sentToken) {
    return current
  }

  const refreshToken = localStorage.getItem('refresh_token')
  if (!refreshToken) {
    throw new Error('リフレッシュトークンがありません')
  }

  try {
    const res = await axios.post(`${BASE_URL}/api/auth/refresh`, {
      refresh_token: refreshToken,
    })
    const { access_token, refresh_token: newRefreshToken } = res.data
    localStorage.setItem('access_token', access_token)
    localStorage.setItem('refresh_token', newRefreshToken)
    return access_token
  } catch (e) {
    // ロックが使えない環境（HTTP の LAN アクセスなど）では、別のタブと同時にリフレッシュして負けることがある。
    // その間に別のタブが新しいトークンを保存していれば、それを使う（ここでログアウトすると、勝ったタブのトークンまで消してしまう）
    const latest = localStorage.getItem('access_token')
    if (localStorage.getItem('refresh_token') !== refreshToken && latest) {
      return latest
    }
    throw e
  }
}

/** Web Locks API でタブ間の排他を取って実行する。使えない環境（安全でないコンテキスト）ではそのまま実行する */
function withRefreshLock<T>(fn: () => Promise<T>): Promise<T> {
  if (typeof navigator !== 'undefined' && navigator.locks) {
    return navigator.locks.request(REFRESH_LOCK_NAME, fn)
  }
  return fn()
}

/**
 * リフレッシュの失敗が一時的なものか（サーバーに届かなかった、またはサーバー側のエラー）。
 * サーバーがトークンを断った（4xx）ときと、リフレッシュトークンを持っていないときは、ログインし直すしかない。
 */
function isTemporaryFailure(e: unknown): boolean {
  if (!axios.isAxiosError(e)) {
    return false
  }
  return !e.response || e.response.status >= 500
}

/** リクエストに付けた Bearer トークンを取り出す */
function bearerToken(config: AxiosRequestConfig): string | null {
  const header = config.headers?.['Authorization']
  if (typeof header !== 'string' || !header.startsWith('Bearer ')) {
    return null
  }
  return header.slice('Bearer '.length)
}

function redirectToLogin() {
  localStorage.removeItem('access_token')
  localStorage.removeItem('refresh_token')
  window.location.href = '/login'
}
