<template>
  <div id="app">
    <!-- 認証済みの場合はヘッダー・ナビを表示 -->
    <template v-if="authStore.isLoggedIn">
      <!-- 管理者画面: ナビ・ヘッダーなしの独立レイアウト -->
      <template v-if="isAdminRoute">
        <div class="admin-layout">
          <router-view v-slot="{ Component }">
            <Transition name="page" mode="out-in" @enter="notifyPageEnter">
              <component :is="Component" />
            </Transition>
          </router-view>
        </div>
      </template>

      <!-- 通常画面 -->
      <template v-else>
        <AppHeader :nav-collapsed="navCollapsed" />
        <div class="layout">
          <AppNav
            :collapsed="navCollapsed"
            @toggle="navCollapsed = !navCollapsed"
            @open-transaction-form="onNavAddTransaction"
          />
          <main class="main-content" :class="{ 'nav-collapsed': navCollapsed }">
            <div v-for="w in systemWarnings" :key="w.type" class="system-warning">
              <span class="system-warning-text"><TriangleAlert :size="18" :stroke-width="1.75" class="system-warning-icon" /> {{ w.message }}</span>
              <button class="warning-detail-btn" @click="activeWarning = w">詳細</button>
            </div>
            <!-- 口座切り替え時は key を変えて各ビューを再マウントし、データを取り直す -->
            <router-view v-slot="{ Component }">
              <Transition name="page" mode="out-in" @enter="notifyPageEnter">
                <component :is="Component" :key="accountStore.currentAccountId ?? ''" />
              </Transition>
            </router-view>
          </main>
        </div>

        <!-- 警告詳細モーダル -->
        <Teleport to="body">
          <div v-if="activeWarning" class="modal-overlay" @click.self="activeWarning = null">
            <div class="modal-content">
              <div class="modal-header">
                <h3 class="modal-title"><TriangleAlert :size="18" :stroke-width="1.75" class="modal-title-icon" /> システム警告</h3>
                <button class="modal-close" aria-label="閉じる" @click="activeWarning = null"><X :size="18" :stroke-width="1.75" /></button>
              </div>
              <div class="modal-body">
                <p class="modal-message">{{ activeWarning.message }}</p>
                <template v-if="activeWarning.type === 'jpholiday_outdated'">
                  <h4>対応手順</h4>
                  <ol class="steps">
                    <li>開発マシンでプロジェクトディレクトリに移動します
                      <code>cd /path/to/kakeibo/backend</code>
                    </li>
                    <li>jpholidayのロックを最新版に更新します
                      <code>uv lock --upgrade-package jpholiday</code>
                    </li>
                    <li>変更をコミット・デプロイし、Dockerイメージを再ビルドします
                      <code>docker compose build backend</code>
                      <code>docker compose up -d backend</code>
                    </li>
                  </ol>
                  <p class="note">※ この警告は更新後、最大24時間以内に自動で消えます。</p>
                </template>
              </div>
            </div>
          </div>
        </Teleport>

        <!-- グローバルな取引追加モーダル -->
        <TransactionForm
          v-if="transactionFormStore.isOpen"
          :transaction="null"
          :initial-receipt-file="transactionFormStore.initialReceiptFile"
          @close="transactionFormStore.close()"
          @saved="onGlobalTransactionSaved"
        />

        <!-- 月次登録リマインダーモーダル -->
        <RecurringReminderModal
          v-if="showRecurringReminder"
          @go="onRecurringReminderGo"
          @dismiss="onRecurringReminderDismiss"
          @close="showRecurringReminder = false"
        />
      </template>
    </template>

    <!-- 未認証の場合はログイン画面のみ -->
    <template v-else>
      <router-view />
    </template>

    <!-- グローバルUI（認証状態問わず） -->
    <AppToast />
    <OfflineBanner />
    <ConfirmDialog />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { TriangleAlert, X } from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { useAccountStore } from '@/stores/account'
import { getSystemWarnings, type SystemWarning } from '@/api/system'
import { listRecurring } from '@/api/recurring'
import { getReminderStatus, suppressReminder } from '@/api/recurringReminder'
import AppHeader from '@/components/layout/AppHeader.vue'
import AppNav from '@/components/layout/AppNav.vue'
import TransactionForm from '@/components/transaction/TransactionForm.vue'
import AppToast from '@/components/common/AppToast.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import OfflineBanner from '@/components/common/OfflineBanner.vue'
import RecurringReminderModal from '@/components/common/RecurringReminderModal.vue'
import { notifyPageEnter } from '@/router'
import { useToast } from '@/stores/toast'
import { useTransactionFormStore } from '@/stores/transactionForm'
import type { TransactionResponse } from '@/types'

const authStore = useAuthStore()
const accountStore = useAccountStore()
const toast = useToast()
const route = useRoute()
const router = useRouter()
const transactionFormStore = useTransactionFormStore()
const navCollapsed = ref(false)
const systemWarnings = ref<SystemWarning[]>([])
const activeWarning = ref<SystemWarning | null>(null)
const showRecurringReminder = ref(false)
// MonthlyGenerate 滞在中に口座切り替えが発生した場合の保留フラグ
const pendingReminderCheck = ref(false)

/** 現在の JST 年月を "YYYY-MM" 形式で返す */
function getJSTMonthKey(): string {
  const jst = new Date(new Date().toLocaleString('en-US', { timeZone: 'Asia/Tokyo' }))
  return `${jst.getFullYear()}-${String(jst.getMonth() + 1).padStart(2, '0')}`
}

/** 月次登録リマインダーを表示すべきか確認する */
async function checkRecurringReminder(): Promise<void> {
  const accountId = accountStore.currentAccountId
  if (!accountId || !authStore.isLoggedIn) return
  // 月次登録画面自体では表示しない
  if (route.name === 'MonthlyGenerate') return

  try {
    const [status, list] = await Promise.all([
      getReminderStatus(accountId, getJSTMonthKey()),
      listRecurring(accountId),
    ])
    if (!status.suppressed && list.some((r) => r.is_active)) {
      showRecurringReminder.value = true
    }
  } catch {
    // 取得失敗時はモーダルを出さない
  }
}

function onRecurringReminderGo(): void {
  showRecurringReminder.value = false
  router.push({ name: 'MonthlyGenerate' })
}

async function onRecurringReminderDismiss(): Promise<void> {
  showRecurringReminder.value = false
  const accountId = accountStore.currentAccountId
  if (!accountId) return
  try {
    await suppressReminder(accountId, getJSTMonthKey(), 'dismissed')
  } catch {
    // 失敗しても UI 上は閉じる
  }
}

const isAdminRoute = computed(() => route.name === 'Admin')
const themeColor = computed(() => accountStore.currentAccount?.theme_color ?? '#1a56a0')

// テーマカラーをCSS変数としてdocumentに適用
watch(themeColor, (color) => {
  document.documentElement.style.setProperty('--theme-color', color)
  document.documentElement.style.setProperty('--theme-color-hover', adjustBrightness(color, -10))
  document.documentElement.style.setProperty('--theme-color-dark', adjustBrightness(color, -40))
  document.documentElement.style.setProperty('--theme-color-bg', color + '1a')
  document.documentElement.style.setProperty('--theme-color-border', color + '66')
}, { immediate: true })

function adjustBrightness(hex: string, amount: number): string {
  const num = parseInt(hex.replace('#', ''), 16)
  const r = Math.min(255, Math.max(0, ((num >> 16) & 0xff) + amount))
  const g = Math.min(255, Math.max(0, ((num >> 8) & 0xff) + amount))
  const b = Math.min(255, Math.max(0, (num & 0xff) + amount))
  return `#${((r << 16) | (g << 8) | b).toString(16).padStart(6, '0')}`
}

function onGlobalTransactionSaved(saved: TransactionResponse): void {
  transactionFormStore.close()
  // 一覧画面以外から追加した場合は行が見えないので、保存できたことをトーストで伝える
  toast(`「${saved.description || '取引'}」を追加しました`, 'success')
}

function onNavAddTransaction(): void {
  if (route.path === '/transactions') {
    router.replace({ path: '/transactions', query: { ...route.query, add: '1' } })
  } else {
    transactionFormStore.open()
  }
}

async function fetchWarnings(): Promise<void> {
  try {
    systemWarnings.value = await getSystemWarnings()
  } catch {
    systemWarnings.value = []
  }
}

// ログイン済みなら警告・口座を取得
onMounted(() => {
  if (authStore.isLoggedIn) {
    fetchWarnings()
    accountStore.fetchAccounts()
  }
})

// ログイン状態が変わったときも取得
watch(() => authStore.isLoggedIn, (loggedIn) => {
  if (loggedIn) {
    fetchWarnings()
    accountStore.fetchAccounts()
  } else {
    systemWarnings.value = []
    showRecurringReminder.value = false
    accountStore.reset()
  }
})

// 口座が確定したらリマインダーチェック
watch(() => accountStore.currentAccountId, (accountId) => {
  if (accountId) {
    if (route.name === 'MonthlyGenerate') {
      // MonthlyGenerate 滞在中は表示しないが、後で再チェックするよう保留
      pendingReminderCheck.value = true
    } else {
      checkRecurringReminder()
    }
  }
})

// MonthlyGenerate から離れたとき、保留中のチェックがあれば実行
watch(() => route.name, (newName) => {
  if (newName !== 'MonthlyGenerate' && pendingReminderCheck.value && accountStore.currentAccountId) {
    pendingReminderCheck.value = false
    checkRecurringReminder()
  }
})
</script>

<style>
@import '@/styles/variables.css';

/* グローバルスタイル */
:root {
  --theme-color: #1a56a0;
  --theme-color-hover: #104a90;
  --theme-color-dark: #0e3570;
  --theme-color-bg: #1a56a01a;
  --theme-color-border: #1a56a066;
}

/* 保存直後の行のハイライト（utils/highlightTransaction.ts が付与）
   口座のテーマカラー（赤系もあり得る）に依存するとエラー表示に見えるため、正常処理を示す青系の info トークンで固定する */
.row-highlight {
  border-radius: 6px;
  animation: row-highlight 2.4s ease-out;
}

@keyframes row-highlight {
  0%,
  35% {
    background-color: var(--color-info-bg);
    box-shadow: 0 0 0 2px var(--color-info-border);
  }

  100% {
    background-color: transparent;
    box-shadow: 0 0 0 2px transparent;
  }
}

@media (prefers-reduced-motion: reduce) {
  .row-highlight {
    animation-timing-function: steps(1, end);
  }
}

/* スワイプで月を移動したときの方向フィードバック（composables/useMonthSwipe.ts が付与） */
.month-swipe-next {
  animation: month-swipe-next 0.25s ease-out;
}

.month-swipe-prev {
  animation: month-swipe-prev 0.25s ease-out;
}

@keyframes month-swipe-next {
  from {
    opacity: 0;
    transform: translateX(16px);
  }
}

@keyframes month-swipe-prev {
  from {
    opacity: 0;
    transform: translateX(-16px);
  }
}

/* ページトランジション */
.page-enter-active,
.page-leave-active {
  transition: opacity 0.15s ease;
}

.page-enter-from,
.page-leave-to {
  opacity: 0;
}

*,
*::before,
*::after {
  box-sizing: border-box;
}

html {
  font-size: 16px;
}

body {
  margin: 0;
  font-family:
    -apple-system,
    BlinkMacSystemFont,
    'Segoe UI',
    'Hiragino Sans',
    'Hiragino Kaku Gothic ProN',
    'Noto Sans JP',
    sans-serif;
  background: #f3f4f6;
  color: #111827;
  -webkit-font-smoothing: antialiased;
}

/* スクロールバー */
::-webkit-scrollbar {
  width: 4px;
}

::-webkit-scrollbar-track {
  background: transparent;
}

::-webkit-scrollbar-thumb {
  background: #d1d5db;
  border-radius: 2px;
}

/* フォーム要素リセット */
input,
select,
textarea,
button {
  font-family: inherit;
}

a {
  color: inherit;
}
</style>

<style scoped>
#app {
  min-height: 100dvh;
}

.admin-layout {
  min-height: 100dvh;
  background: #f3f4f6;
}

.layout {
  display: flex;
  min-height: calc(100dvh - 56px);
}

.main-content {
  flex: 1;
  padding: 1rem;
  /* モバイル: ボトムナビ分の余白 */
  padding-bottom: calc(60px + 1rem);
  max-width: 100%;
  /* hidden ではなく clip を使う: hidden はスクロールコンテナを作成し sticky 子要素が機能しなくなるため */
  overflow-x: clip;
}

@media (min-width: 768px) {
  .layout {
    min-height: 100dvh;
  }

  .main-content {
    margin-left: 200px;
    padding: 1.5rem;
    padding-top: calc(56px + 1.5rem);
    padding-bottom: 1.5rem;
    transition: margin-left 0.2s ease;
  }

  .main-content.nav-collapsed {
    margin-left: 52px;
  }
}

.system-warning-text {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
}

.system-warning-icon {
  flex-shrink: 0;
}

.system-warning {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  background: #fffbeb;
  border: 1px solid #f59e0b;
  border-radius: 8px;
  padding: 0.75rem 1rem;
  margin-bottom: 0.75rem;
  font-size: 0.85rem;
  color: #92400e;
}

.warning-detail-btn {
  background: #f59e0b;
  color: #fff;
  border: none;
  border-radius: 4px;
  padding: 0.25rem 0.6rem;
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
}

.warning-detail-btn:hover {
  background: #d97706;
}

.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  padding: 1rem;
}

.modal-content {
  background: #fff;
  border-radius: 12px;
  max-width: 500px;
  width: 100%;
  max-height: 80dvh;
  overflow-y: auto;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.2);
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 1rem 1.25rem;
  border-bottom: 1px solid #e5e7eb;
}

.modal-title {
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  color: #92400e;
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
}

.modal-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: none;
  border: none;
  color: #6b7280;
  cursor: pointer;
  line-height: 1;
  padding: 0.15rem 0.25rem;
  border-radius: 4px;
}

.modal-close:hover {
  color: #111827;
}

.modal-body {
  padding: 1.25rem;
}

.modal-message {
  margin: 0 0 1rem;
  font-size: 0.9rem;
  color: #92400e;
  background: #fffbeb;
  border-radius: 6px;
  padding: 0.75rem;
}

.modal-body h4 {
  margin: 0 0 0.75rem;
  font-size: 0.95rem;
  font-weight: 700;
  color: #111827;
}

.steps {
  margin: 0 0 1rem;
  padding-left: 1.25rem;
}

.steps li {
  margin-bottom: 0.75rem;
  font-size: 0.85rem;
  color: #374151;
  line-height: 1.6;
}

.steps code {
  display: block;
  margin-top: 0.3rem;
  background: #f3f4f6;
  border-radius: 4px;
  padding: 0.4rem 0.6rem;
  font-size: 0.8rem;
  color: #1f2937;
  font-family: 'SF Mono', Monaco, 'Cascadia Code', monospace;
}

.note {
  margin: 0;
  font-size: 0.8rem;
  color: #6b7280;
}
</style>
