<template>
  <header class="app-header" :class="{ 'nav-collapsed': navCollapsed }">
    <div class="header-inner">
      <!-- 左: 月ナビ（取引一覧・レシート一覧） -->
      <div v-if="showMonthNav" class="month-nav">
        <button class="month-nav-btn" aria-label="前の月" @click="goToPrevMonth"><ChevronLeft :size="18" :stroke-width="1.75" /></button>
        <span class="month-label" data-month-label>{{ formatMonth(currentMonth) }}</span>
        <button class="month-nav-btn" aria-label="次の月" :disabled="isNextMonthDisabled" @click="goToNextMonth"><ChevronRight :size="18" :stroke-width="1.75" /></button>
      </div>
      <!-- 左: 戻るボタン（検索画面） -->
      <div v-else-if="showBackNav" class="back-nav">
        <button class="back-nav-btn" @click="router.back()"><ChevronLeft :size="16" :stroke-width="1.75" /> {{ backLabel }}</button>
      </div>
      <div v-else class="header-left-empty" />

      <!-- 右: 口座選択 -->
      <div v-if="accountStore.accounts.length > 1" class="account-selector">
        <select
          :value="accountStore.currentAccountId ?? ''"
          class="account-select"
          @change="onAccountChange"
        >
          <option v-for="acc in accountStore.accounts" :key="acc.id" :value="acc.id">
            {{ acc.name }}
          </option>
        </select>
      </div>
      <div v-else-if="accountStore.currentAccount" class="account-name-display">
        {{ accountStore.currentAccount.name }}
      </div>
    </div>
  </header>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { useRoute, useRouter } from 'vue-router'
import { useAccountStore } from '@/stores/account'
import { useMasterStore } from '@/stores/master'
import { useTransactionStore } from '@/stores/transactions'
import { formatMonth, addMonths, toMonthStr } from '@/utils/format'
import { useMonthSwipe } from '@/composables/useMonthSwipe'

defineProps<{
  navCollapsed: boolean
}>()

const route = useRoute()
const router = useRouter()
const accountStore = useAccountStore()
const masterStore = useMasterStore()
const transactionStore = useTransactionStore()

function onAccountChange(e: Event): void {
  const id = (e.target as HTMLSelectElement).value
  accountStore.selectAccount(id)
  // ストアを無効化（router-view の key 変更で各ビューが再マウントされ再取得される）
  masterStore.invalidate()
  transactionStore.invalidate()
}

// 月ナビ（取引一覧ページで使用。詳しい分析ページはページ内の「対象月」で選ぶ）
const showMonthNav = computed(() => route.name === 'TransactionList')

// 戻るナビ
const backNavRoutes: Record<string, string> = {
  Search: '取引一覧',
}
const showBackNav = computed(() => route.name != null && route.name.toString() in backNavRoutes)
const backLabel = computed(() => route.name != null ? (backNavRoutes[route.name.toString()] ?? '戻る') : '戻る')

function isValidMonth(s: unknown): s is string {
  return typeof s === 'string' && /^\d{4}-\d{2}$/.test(s)
}

const currentMonth = computed(() =>
  isValidMonth(route.query.month) ? route.query.month : toMonthStr(new Date()),
)

const maxMonth = computed(() => {
  const now = new Date()
  return toMonthStr(new Date(now.getFullYear(), now.getMonth() + 2, 1))
})

const isNextMonthDisabled = computed(() => currentMonth.value >= maxMonth.value)

function goToPrevMonth(): void {
  router.replace({ query: { ...route.query, month: addMonths(currentMonth.value, -1) } })
}

function goToNextMonth(): void {
  if (!isNextMonthDisabled.value) {
    router.replace({ query: { ...route.query, month: addMonths(currentMonth.value, 1) } })
  }
}

// スマホでは画面の左右スワイプでも月を移動できる
useMonthSwipe({
  enabled: showMonthNav,
  canGoNext: computed(() => !isNextMonthDisabled.value),
  onPrev: goToPrevMonth,
  onNext: goToNextMonth,
})
</script>

<style scoped>
.app-header {
  background: var(--theme-color);
  color: #fff;
  position: sticky;
  top: 0;
  z-index: 100;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.15);
}

.header-inner {
  padding: 0 1rem;
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.header-left-empty {
  flex: 1;
}

.account-selector {
  display: flex;
  align-items: center;
}

.account-select {
  background: rgba(255, 255, 255, 0.15);
  color: #fff;
  border: 1px solid rgba(255, 255, 255, 0.4);
  border-radius: 4px;
  padding: 0.25rem 0.5rem;
  font-size: 0.85rem;
  cursor: pointer;
  max-width: 12rem;
  overflow: hidden;
  text-overflow: ellipsis;
}

.account-select option {
  background: var(--theme-color);
  color: #fff;
}

.account-name-display {
  font-size: 0.85rem;
  opacity: 0.85;
  font-weight: 600;
}

/* 月ナビ */
.month-nav {
  display: flex;
  align-items: center;
  gap: 0;
}

.month-label {
  font-size: 1rem;
  font-weight: 700;
  color: #fff;
  min-width: 7.5rem;
  text-align: center;
  letter-spacing: 0.02em;
}

.month-nav-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  padding: 0.5rem 0.75rem;
  cursor: pointer;
  color: rgba(255, 255, 255, 0.8);
  line-height: 1;
  border-radius: 6px;
  transition: background 0.15s, color 0.15s;
}

.month-nav-btn:hover {
  background: rgba(255, 255, 255, 0.15);
  color: #fff;
}

.month-nav-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

/* 戻るナビ */
.back-nav {
  flex: 1;
}

.back-nav-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.2rem;
  background: transparent;
  border: none;
  padding: 0.4rem 0.6rem;
  cursor: pointer;
  color: rgba(255, 255, 255, 0.9);
  font-size: 0.95rem;
  font-weight: 600;
  line-height: 1;
  border-radius: 6px;
  transition: background 0.15s, color 0.15s;
}

.back-nav-btn:hover {
  background: rgba(255, 255, 255, 0.15);
  color: #fff;
}

/* PC版: サイドバーの右隣から始まる */
@media (min-width: 768px) {
  .app-header {
    position: fixed;
    top: 0;
    left: 200px;
    right: 0;
    transition: left 0.2s ease;
  }

  .app-header.nav-collapsed {
    left: 52px;
  }


}
</style>
