/** Vue Router 設定 */

import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/LoginView.vue'),
    meta: { requiresAuth: false },
  },
  {
    // SSO の画面から戻ってくる先（SSO のサーバーに登録する URL なので、変えるときは両方を変える）
    path: '/login/sso',
    name: 'SsoCallback',
    component: () => import('@/views/SsoCallbackView.vue'),
    meta: { requiresAuth: false },
  },
  {
    path: '/',
    name: 'Dashboard',
    component: () => import('@/views/DashboardView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/transactions',
    name: 'TransactionList',
    component: () => import('@/views/TransactionListView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/search',
    name: 'Search',
    component: () => import('@/views/SearchView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/reports',
    name: 'Reports',
    component: () => import('@/views/ReportsView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/settings',
    name: 'Settings',
    component: () => import('@/views/SettingsView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/import',
    name: 'PdfImport',
    component: () => import('@/views/PdfImportView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/recent',
    name: 'RecentTransactions',
    component: () => import('@/views/RecentTransactionsView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/monthly-generate',
    name: 'MonthlyGenerate',
    component: () => import('@/views/MonthlyGenerateView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/receipt-items',
    name: 'ReceiptItems',
    component: () => import('@/views/ReceiptItemsView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/e7f3a2',
    name: 'Admin',
    component: () => import('@/views/AdminView.vue'),
    meta: { requiresAuth: true },
  },
]

// ページ切り替えトランジション（App.vue の <Transition mode="out-in">）で
// 新しいページが挿入されるのを待つための仕組み。
// 旧ページのフェードアウト中にスクロール位置を変えると、消えかけの旧ページが跳ねて見えるため、
// 新ページの enter まで待ってからスクロールする。
const PAGE_ENTER_TIMEOUT_MS = 500
let resolvePageEnter: (() => void) | null = null

/** App.vue のページトランジションの enter フックから呼び、待機中のスクロール処理を再開させる */
export function notifyPageEnter(): void {
  resolvePageEnter?.()
}

/** 新しいページが挿入されるまで待つ（トランジションが発生しない場合に備えてタイムアウト付き） */
function waitForPageEnter(): Promise<void> {
  // 連続して遷移した場合は、前の待機を先に解放しておく
  resolvePageEnter?.()
  return new Promise((resolve) => {
    const done = (): void => {
      clearTimeout(timer)
      if (resolvePageEnter === done) resolvePageEnter = null
      resolve()
    }
    const timer = setTimeout(done, PAGE_ENTER_TIMEOUT_MS)
    resolvePageEnter = done
  })
}

const SCROLLABLE_HEIGHT_TIMEOUT_MS = 1000

/**
 * 指定位置までスクロールできる高さにページが伸びるまで待つ（タイムアウト付き）。
 * Transition の enter 時点では新しいページのレイアウト高さがまだ反映されておらず、
 * そのままスクロールすると位置が 0 に丸められてしまうため、毎フレーム高さを確認する。
 * データ取得後に高さが伸びる画面にもある程度対応できる。
 */
function waitForScrollableHeight(top: number): Promise<void> {
  return new Promise((resolve) => {
    const start = performance.now()
    const check = (): void => {
      const reached = document.documentElement.scrollHeight >= top + window.innerHeight
      if (reached || performance.now() - start >= SCROLLABLE_HEIGHT_TIMEOUT_MS) {
        resolve()
        return
      }
      requestAnimationFrame(check)
    }
    check()
  })
}

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior(to, from, savedPosition) {
    // 同じ画面内でのクエリ変更（月ナビ・タブ切り替え等）ではスクロール位置を維持する
    if (to.path === from.path) {
      return savedPosition ?? false
    }
    // 初回表示（リロード等）はトランジションが発生しないので待たない
    if (from.matched.length === 0) {
      return savedPosition ?? { top: 0 }
    }
    // 別の画面へ移動したときは先頭から表示し、ブラウザの戻る/進むでは元の位置を復元する
    return waitForPageEnter().then(async () => {
      if (!savedPosition) return { top: 0 }
      await waitForScrollableHeight(savedPosition.top)
      return savedPosition
    })
  },
})

// ナビゲーションガード: 未ログイン時はログイン画面へ
router.beforeEach((to) => {
  const requiresAuth = to.meta.requiresAuth !== false
  const isLoggedIn = !!localStorage.getItem('access_token')

  if (requiresAuth && !isLoggedIn) {
    return { name: 'Login' }
  }

  if (to.name === 'Login' && isLoggedIn) {
    return { name: 'Dashboard' }
  }

  return true
})

export default router
