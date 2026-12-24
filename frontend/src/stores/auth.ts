/** 認証状態管理ストア */

import { defineStore } from 'pinia'
import { ref } from 'vue'
import { login as apiLogin, logout as apiLogout, setup as apiSetup } from '@/api/auth'
import { fetchMe } from '@/api/users'
import type { LoginRequest, SetupRequest } from '@/types'

export const useAuthStore = defineStore('auth', () => {
  const isLoggedIn = ref<boolean>(!!localStorage.getItem('access_token'))
  const username = ref<string>(localStorage.getItem('username') ?? '')
  const isAdmin = ref<boolean>(localStorage.getItem('is_admin') === 'true')
  const currentUserId = ref<string>(localStorage.getItem('current_user_id') ?? '')
  // LDAP のユーザーはこのアプリでパスワードを変えられない（NAS で変える）
  const isLdapUser = ref<boolean>(localStorage.getItem('auth') === 'ldap')

  /** /api/auth/me からユーザー情報を取得して isAdmin を更新する */
  async function fetchProfile(): Promise<void> {
    try {
      const me = await fetchMe()
      // LDAP のユーザーは入力と違う大文字小文字で登録されていることがあるので、サーバーの表記にそろえる
      username.value = me.username
      localStorage.setItem('username', me.username)
      isAdmin.value = me.is_admin
      currentUserId.value = me.id
      localStorage.setItem('is_admin', String(me.is_admin))
      localStorage.setItem('current_user_id', me.id)
      isLdapUser.value = me.auth === 'ldap'
      localStorage.setItem('auth', me.auth)
    } catch {
      // 取得失敗時はそのまま
    }
  }

  /** ログイン処理 */
  async function login(data: LoginRequest): Promise<void> {
    const tokens = await apiLogin(data)
    localStorage.setItem('access_token', tokens.access_token)
    localStorage.setItem('refresh_token', tokens.refresh_token)
    localStorage.setItem('username', data.username)
    isLoggedIn.value = true
    username.value = data.username
    await fetchProfile()
  }

  /** 初回セットアップ処理 */
  async function setup(data: SetupRequest): Promise<void> {
    await apiSetup(data)
    // セットアップ後にログイン
    await login({ username: data.username, password: data.password })
  }

  /** ログアウト処理 */
  async function logout(): Promise<void> {
    const refreshToken = localStorage.getItem('refresh_token')
    if (refreshToken) {
      try {
        await apiLogout({ refresh_token: refreshToken })
      } catch {
        // ログアウト API が失敗してもローカルは削除する
      }
    }
    localStorage.removeItem('access_token')
    localStorage.removeItem('refresh_token')
    localStorage.removeItem('username')
    localStorage.removeItem('is_admin')
    localStorage.removeItem('current_user_id')
    localStorage.removeItem('auth')
    isLdapUser.value = false
    isLoggedIn.value = false
    username.value = ''
    isAdmin.value = false
    currentUserId.value = ''
  }

  return { isLoggedIn, username, isAdmin, currentUserId, isLdapUser, login, setup, logout, fetchProfile }
})
