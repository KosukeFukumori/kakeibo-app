<template>
  <div class="reports-view">
    <div class="page-header">
      <h1 class="page-title">詳しい分析</h1>
      <label class="month-picker">
        <span class="month-picker-label">対象月</span>
        <input
          :value="selectedMonth"
          type="month"
          :max="maxMonth"
          class="month-input"
          @input="onMonthInput"
        />
      </label>
    </div>

    <LoadingSpinner v-if="isLoading" label="集計を読み込み中..." />
    <div v-else-if="error" class="state-card error">{{ error }}</div>

    <template v-else-if="overview">
      <section class="panel-card">
        <div class="section-header">
          <h2 class="section-title">
            <span class="title-icon"><Scale :size="18" :stroke-width="1.75" /></span>
            収支サマリー
          </h2>
          <span class="section-caption">{{ formatMonth(selectedMonth) }}・{{ overview.transaction_count }}件の取引</span>
        </div>
        <div class="summary-grid">
          <div class="summary-item income">
            <span class="summary-label">収入</span>
            <span class="summary-amount">{{ formatCurrency(overview.income_total) }}</span>
            <span class="summary-sub">{{ overview.income_transaction_count }}件</span>
          </div>
          <div class="summary-item expense">
            <span class="summary-label">支出</span>
            <span class="summary-amount">{{ formatCurrency(overview.expense_total) }}</span>
            <span class="summary-sub">{{ overview.expense_transaction_count }}件</span>
          </div>
          <div
            class="summary-item balance"
            :class="overview.balance >= 0 ? 'surplus' : 'deficit'"
          >
            <span class="summary-label">差額</span>
            <span class="summary-amount">
              {{ overview.balance >= 0 ? '+' : '' }}{{ formatCurrency(overview.balance) }}
            </span>
            <span class="summary-sub">収入 - 支出</span>
          </div>
        </div>
      </section>

      <section class="content-grid">
        <article class="panel-card wide">
          <div class="panel-header">
            <div class="panel-heading">
              <h2 class="section-title">
                <span class="title-icon"><ChartPie :size="18" :stroke-width="1.75" /></span>
                支出カテゴリ内訳
              </h2>
              <p class="panel-description">
                対象月と、対象月を除いた直前{{ averageMonths }}か月の{{ comparisonModeLabel }}を比較します。
              </p>
            </div>
            <div class="expense-tools">
              <label class="tool-select-wrap">
                <span class="tool-select-label">平均期間</span>
                <select :value="String(averageMonths)" class="tool-select" @change="onAverageMonthsChange">
                  <option value="3">直前3か月</option>
                  <option value="6">直前6か月</option>
                  <option value="12">直前12か月</option>
                </select>
              </label>
              <label class="tool-select-wrap">
                <span class="tool-select-label">比較指標</span>
                <select :value="comparisonMode" class="tool-select" @change="onComparisonModeChange">
                  <option value="average">平均</option>
                  <option value="median">中央値</option>
                </select>
              </label>
              <span class="panel-caption">{{ expenseAverageLabel }}</span>
            </div>
          </div>
          <EmptyState
            v-if="mergedExpenseRows.length === 0"
            :icon="ChartPie"
            message="この月の支出はまだありません"
          />
          <ul v-else class="breakdown-list">
            <li v-for="item in mergedExpenseRows" :key="`expense-${item.category_id ?? item.category_name}`" class="breakdown-item">
              <div class="breakdown-head">
                <div>
                  <strong class="breakdown-name">{{ item.category_name }}</strong>
                  <span class="breakdown-count">当月 {{ item.transaction_count }}件</span>
                </div>
                <div class="breakdown-values">
                  <span class="breakdown-amount">{{ formatCurrency(item.total_amount) }}</span>
                  <span class="breakdown-ratio">構成比 {{ formatPercent(item.ratio) }}</span>
                </div>
              </div>
              <div class="comparison-row">
                <span class="comparison-label current">当月</span>
                <div class="bar-track">
                  <div class="bar expense-bar" :style="barStyle(item.total_amount, expenseScaleMax)"></div>
                </div>
                <span class="comparison-value">{{ formatCurrency(item.total_amount) }}</span>
              </div>
              <div class="comparison-row">
                <span class="comparison-label average">{{ comparisonModeLabel }}</span>
                <div class="bar-track">
                  <div class="bar average-bar" :style="barStyle(item.comparison_amount, expenseScaleMax)"></div>
                </div>
                <span class="comparison-value muted">{{ formatCurrency(item.comparison_amount) }}</span>
              </div>
              <span class="delta-chip" :class="item.delta >= 0 ? 'over' : 'under'">
                {{ comparisonModeLabel }}比 {{ item.delta >= 0 ? '+' : '' }}{{ formatCurrency(item.delta) }}
              </span>
            </li>
          </ul>
        </article>

        <article class="panel-card wide">
          <div class="panel-header">
            <h2 class="section-title">
              <span class="title-icon"><CalendarDays :size="18" :stroke-width="1.75" /></span>
              日別の収支
            </h2>
          </div>
          <EmptyState
            v-if="activeDays.length === 0"
            :icon="CalendarDays"
            message="この月の取引はまだありません"
          />
          <div v-else class="calendar">
            <div class="calendar-dow-row">
              <span
                v-for="(dow, di) in ['日', '月', '火', '水', '木', '金', '土']"
                :key="dow"
                class="calendar-dow"
                :class="{ 'dow-sun': di === 0, 'dow-sat': di === 6 }"
              >{{ dow }}</span>
            </div>
            <div v-for="(week, wi) in calendarWeeks" :key="wi" class="calendar-week">
              <div
                v-for="(cell, di) in week"
                :key="di"
                class="calendar-cell"
                :class="{
                  'cell-out': !cell.day,
                  'cell-has-data': cell.summary && (cell.summary.income_total || cell.summary.expense_total),
                  'cell-today': cell.date === todayStr,
                  'cell-sun': di === 0,
                  'cell-sat': di === 6,
                }"
              >
                <template v-if="cell.day">
                  <span class="cell-day-num">{{ cell.day }}</span>
                  <div class="cell-amounts">
                    <span class="cell-income" :class="{ invisible: !cell.summary?.income_total }">
                      +{{ cell.summary?.income_total ? formatShort(cell.summary.income_total) : '' }}
                    </span>
                    <span class="cell-expense" :class="{ invisible: !cell.summary?.expense_total }">
                      -{{ cell.summary?.expense_total ? formatShort(cell.summary.expense_total) : '' }}
                    </span>
                  </div>
                </template>
              </div>
            </div>
          </div>
        </article>

        <article class="panel-card wide">
          <div class="panel-header">
            <h2 class="section-title">
              <span class="title-icon"><TrendingUp :size="18" :stroke-width="1.75" /></span>
              直近6か月の推移
            </h2>
          </div>
          <div class="trend-list">
            <div v-for="item in overview.monthly_trend" :key="item.month" class="trend-item">
              <div class="trend-meta">
                <strong class="trend-month">{{ formatMonth(item.month) }}</strong>
                <span :class="['trend-balance', item.balance >= 0 ? 'positive' : 'negative']">
                  {{ item.balance >= 0 ? '+' : '' }}{{ formatCurrency(item.balance) }}
                </span>
              </div>
              <div class="trend-bars">
                <div class="bar-track">
                  <div class="bar income-bar" :style="barStyle(item.income_total, trendMax)"></div>
                </div>
                <span class="trend-value income-text">収入 {{ formatCurrency(item.income_total) }}</span>
              </div>
              <div class="trend-bars">
                <div class="bar-track">
                  <div class="bar expense-bar" :style="barStyle(item.expense_total, trendMax)"></div>
                </div>
                <span class="trend-value expense-text">支出 {{ formatCurrency(item.expense_total) }}</span>
              </div>
            </div>
          </div>
        </article>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CalendarDays, ChartPie, Scale, TrendingUp } from '@lucide/vue'
import { getMonthlyOverview } from '@/api/balance'
import EmptyState from '@/components/common/EmptyState.vue'
import LoadingSpinner from '@/components/common/LoadingSpinner.vue'
import { useAccountStore } from '@/stores/account'
import { formatCurrency, formatMonth, toMonthStr } from '@/utils/format'
import type { DailySummaryItem, MonthlyOverviewResponse } from '@/types'

const route = useRoute()
const router = useRouter()
const accountStore = useAccountStore()

const overview = ref<MonthlyOverviewResponse | null>(null)
const isLoading = ref(false)
const error = ref('')
const allowedAverageMonths = [3, 6, 12] as const
const allowedComparisonModes = ['average', 'median'] as const

function isValidMonth(value: unknown): value is string {
  return typeof value === 'string' && /^\d{4}-\d{2}$/.test(value)
}

const selectedMonth = computed(() =>
  isValidMonth(route.query.month) ? route.query.month : toMonthStr(new Date()),
)

const averageMonths = computed(() => {
  const raw = Number(route.query.avg)
  return allowedAverageMonths.includes(raw as (typeof allowedAverageMonths)[number]) ? raw : 3
})

const comparisonMode = computed(() => {
  const raw = route.query.compare
  return allowedComparisonModes.includes(raw as (typeof allowedComparisonModes)[number])
    ? raw
    : 'average'
})

const comparisonModeLabel = computed(() =>
  comparisonMode.value === 'median' ? '中央値' : '平均',
)

const maxMonth = computed(() => {
  const now = new Date()
  return toMonthStr(new Date(now.getFullYear(), now.getMonth() + 2, 1))
})

const activeDays = computed(() =>
  (overview.value?.daily_summaries ?? []).filter(
    (item) => item.income_total !== 0 || item.expense_total !== 0,
  ),
)

const todayStr = computed(() => {
  const now = new Date()
  const y = now.getFullYear()
  const m = String(now.getMonth() + 1).padStart(2, '0')
  const d = String(now.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
})

interface CalendarCell {
  day: number | null
  date: string | null
  summary: DailySummaryItem | null
}

const calendarWeeks = computed((): CalendarCell[][] => {
  const parts = selectedMonth.value.split('-').map(Number)
  const year = parts[0] ?? new Date().getFullYear()
  const month = parts[1] ?? new Date().getMonth() + 1
  const firstDay = new Date(year, month - 1, 1)
  const daysInMonth = new Date(year, month, 0).getDate()

  const summaryMap = new Map<string, DailySummaryItem>()
  for (const item of overview.value?.daily_summaries ?? []) {
    summaryMap.set(item.date, item)
  }

  const weeks: CalendarCell[][] = []
  let currentWeek: CalendarCell[] = []

  // 月の1日が何曜日か（0=日, 6=土）
  for (let i = 0; i < firstDay.getDay(); i++) {
    currentWeek.push({ day: null, date: null, summary: null })
  }

  for (let day = 1; day <= daysInMonth; day++) {
    const dateStr = `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`
    currentWeek.push({ day, date: dateStr, summary: summaryMap.get(dateStr) ?? null })
    if (currentWeek.length === 7) {
      weeks.push(currentWeek)
      currentWeek = []
    }
  }

  if (currentWeek.length > 0) {
    while (currentWeek.length < 7) {
      currentWeek.push({ day: null, date: null, summary: null })
    }
    weeks.push(currentWeek)
  }

  return weeks
})

function formatShort(amount: number): string {
  const abs = Math.abs(amount)
  if (abs >= 10000) {
    const man = abs / 10000
    return man % 1 === 0 ? `${man}万` : `${man.toFixed(1)}万`
  }
  return abs.toLocaleString('ja-JP')
}

const expenseAverageLabel = computed(() => {
  if (!overview.value?.expense_average_start_month || !overview.value?.expense_average_end_month) {
    return '比較用の過去データはまだありません'
  }

  return `平均対象 ${formatMonth(overview.value.expense_average_start_month)} - ${formatMonth(overview.value.expense_average_end_month)}`
})

const mergedExpenseRows = computed(() => {
  const currentItems = overview.value?.expense_by_category ?? []
  const averageItems = overview.value?.expense_average_by_category ?? []
  const averageMap = new Map(
    averageItems.map((item) => [item.category_id ?? `name:${item.category_name}`, item]),
  )
  const currentMap = new Map(
    currentItems.map((item) => [item.category_id ?? `name:${item.category_name}`, item]),
  )
  const keys = new Set([...currentMap.keys(), ...averageMap.keys()])

  return [...keys]
    .map((key) => {
      const currentItem = currentMap.get(key)
      const averageItem = averageMap.get(key)
      return {
        category_id: currentItem?.category_id ?? averageItem?.category_id ?? null,
        category_name: currentItem?.category_name ?? averageItem?.category_name ?? '未分類',
        total_amount: currentItem?.total_amount ?? 0,
        transaction_count: currentItem?.transaction_count ?? 0,
        ratio: currentItem?.ratio ?? 0,
        average_amount: averageItem?.average_amount ?? 0,
        median_amount: averageItem?.median_amount ?? 0,
      }
    })
    .map((item) => {
      const comparisonAmount =
        comparisonMode.value === 'median' ? item.median_amount : item.average_amount
      return {
        ...item,
        comparison_amount: comparisonAmount,
        delta: item.total_amount - comparisonAmount,
      }
    })
    .sort(
      (left, right) =>
        Math.max(right.total_amount, right.comparison_amount) -
        Math.max(left.total_amount, left.comparison_amount),
    )
})

const expenseScaleMax = computed(() =>
  Math.max(...mergedExpenseRows.value.map((item) => Math.max(item.total_amount, item.comparison_amount)), 1),
)

const trendMax = computed(() =>
  Math.max(
    ...(overview.value?.monthly_trend.flatMap((item) => [item.income_total, item.expense_total]) ?? [1]),
  ),
)

function formatPercent(value: number): string {
  return `${Math.round(value * 100)}%`
}

function barStyle(amount: number, max: number): { width: string } {
  const safeMax = max > 0 ? max : 1
  return { width: `${Math.max((Math.abs(amount) / safeMax) * 100, 6)}%` }
}

function updateMonth(month: string): void {
  router.replace({ query: { ...route.query, month } })
}

function updateAverageMonths(months: number): void {
  router.replace({ query: { ...route.query, avg: String(months) } })
}

function updateComparisonMode(mode: (typeof allowedComparisonModes)[number]): void {
  router.replace({ query: { ...route.query, compare: mode } })
}

function onMonthInput(event: Event): void {
  const value = (event.target as HTMLInputElement).value
  if (!value) return
  updateMonth(value)
}

function onAverageMonthsChange(event: Event): void {
  const value = Number((event.target as HTMLSelectElement).value)
  if (!allowedAverageMonths.includes(value as (typeof allowedAverageMonths)[number])) return
  updateAverageMonths(value)
}

function onComparisonModeChange(event: Event): void {
  const value = (event.target as HTMLSelectElement).value
  if (!allowedComparisonModes.includes(value as (typeof allowedComparisonModes)[number])) return
  updateComparisonMode(value as (typeof allowedComparisonModes)[number])
}

async function fetchOverview(): Promise<void> {
  if (!accountStore.currentAccountId) {
    overview.value = null
    return
  }

  isLoading.value = true
  error.value = ''
  try {
    overview.value = await getMonthlyOverview(
      accountStore.currentAccountId,
      selectedMonth.value,
      averageMonths.value,
    )
  } catch {
    overview.value = null
    error.value = '月次集計の取得に失敗しました'
  } finally {
    isLoading.value = false
  }
}

watch(
  [() => accountStore.currentAccountId, selectedMonth, averageMonths, comparisonMode],
  () => {
    void fetchOverview()
  },
  { immediate: true },
)
</script>

<style scoped>
.reports-view {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

/* ページヘッダー */
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
}

.page-title {
  font-size: 1.1rem;
  font-weight: 700;
  color: var(--color-text-primary);
  margin: 0;
}

.month-picker {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.month-picker-label {
  font-size: 0.78rem;
  color: var(--color-text-muted);
  white-space: nowrap;
}

.month-input {
  border: 1px solid #d1d5db;
  border-radius: var(--radius-md);
  padding: 0.4rem 0.6rem;
  font-size: 0.9rem;
  background: var(--color-bg-card);
  color: var(--color-text-secondary);
}

/* 状態表示 */
.state-card {
  padding: 1rem;
  border-radius: var(--radius-lg);
  background: var(--color-bg-card);
  box-shadow: var(--shadow-sm);
  color: var(--color-text-muted);
}

.state-card.error {
  background: var(--color-danger-bg);
  color: var(--color-danger);
}

/* カード共通 */
.panel-card {
  border-radius: var(--radius-lg);
  padding: 1.25rem;
  background: var(--color-bg-card);
  box-shadow: var(--shadow-sm);
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.75rem;
}

.section-title {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--color-text-secondary);
  margin: 0;
}

.title-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--theme-color);
  line-height: 1;
}

.section-caption {
  font-size: 0.75rem;
  color: var(--color-text-faint);
  white-space: nowrap;
}

/* 収支サマリー（ダッシュボードの「今月の収支」と同じタイル） */
.summary-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0.75rem;
}

.summary-item {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  padding: 0.75rem;
  border-radius: var(--radius-md);
}

.summary-label {
  font-size: 0.7rem;
  color: var(--color-text-muted);
}

.summary-amount {
  font-size: 1.1rem;
  font-weight: 700;
}

.summary-sub {
  font-size: 0.7rem;
  color: var(--color-text-faint);
}

.summary-item.income {
  background: var(--color-info-bg);
}

.summary-item.income .summary-amount {
  color: var(--color-info);
}

.summary-item.expense {
  background: var(--color-danger-bg);
}

.summary-item.expense .summary-amount {
  color: var(--color-danger);
}

.summary-item.balance {
  background: #f0f9ff;
}

.summary-item.surplus .summary-amount {
  color: #0284c7;
}

.summary-item.deficit .summary-amount {
  color: var(--color-danger);
}

/* パネルグリッド */
.content-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 1rem;
}

.panel-card.wide {
  grid-column: span 2;
}

.panel-header {
  display: flex;
  align-items: start;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 1rem;
}

.panel-description {
  margin: 0.35rem 0 0;
  color: var(--color-text-muted);
  font-size: 0.8rem;
}

.expense-tools {
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
  align-items: flex-end;
}

.tool-select-wrap {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.tool-select-label {
  color: var(--color-text-faint);
  font-size: 0.72rem;
  white-space: nowrap;
}

.tool-select {
  border: 1px solid #d1d5db;
  border-radius: 6px;
  padding: 0.35rem 0.65rem;
  font-size: 0.85rem;
  background: var(--color-bg-card);
  color: var(--color-text-secondary);
}

.panel-caption {
  color: var(--color-text-faint);
  font-size: 0.72rem;
  text-align: right;
}

/* カテゴリ内訳 */
.breakdown-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
}

.breakdown-item {
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
  padding: 0.75rem 0;
  border-bottom: 1px solid var(--color-border-light);
}

.breakdown-item:first-child {
  padding-top: 0;
}

.breakdown-item:last-child {
  padding-bottom: 0;
  border-bottom: none;
}

.breakdown-head {
  display: flex;
  justify-content: space-between;
  gap: 0.75rem;
}

.breakdown-name {
  display: block;
  font-size: 0.875rem;
  color: var(--color-text-secondary);
}

.breakdown-count {
  display: inline-block;
  margin-top: 0.2rem;
  color: var(--color-text-faint);
  font-size: 0.72rem;
}

.breakdown-values {
  display: flex;
  flex-direction: column;
  align-items: end;
  gap: 0.1rem;
}

.breakdown-amount {
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--color-text-secondary);
}

.breakdown-ratio {
  color: var(--color-text-muted);
  font-size: 0.75rem;
}

.comparison-row {
  display: grid;
  grid-template-columns: 3.5rem minmax(0, 1fr) auto;
  gap: 0.75rem;
  align-items: center;
}

.comparison-label {
  font-size: 0.72rem;
  font-weight: 600;
}

.comparison-label.current {
  color: var(--color-danger);
}

.comparison-label.average {
  color: var(--color-text-muted);
}

.comparison-value {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--color-text-secondary);
  white-space: nowrap;
}

.comparison-value.muted {
  color: var(--color-text-muted);
}

.delta-chip {
  align-self: flex-end;
  font-size: 0.7rem;
  font-weight: 600;
  border-radius: var(--radius-sm);
  padding: 0.15rem 0.5rem;
}

.delta-chip.over {
  background: var(--color-danger-bg);
  color: var(--color-danger);
}

.delta-chip.under {
  background: var(--color-info-bg);
  color: var(--color-info);
}

/* バー共通（アプリ全体に合わせてグラデーションではなく単色のセマンティックカラーを使う） */
.bar-track {
  width: 100%;
  height: 10px;
  border-radius: 999px;
  background: var(--color-border-light);
  overflow: hidden;
}

.bar {
  height: 100%;
  border-radius: inherit;
}

.income-bar {
  background: var(--color-info);
}

.expense-bar {
  background: var(--color-danger);
}

.average-bar {
  background: var(--color-text-faint);
}

/* カレンダー */
.calendar {
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  overflow: hidden;
}

.calendar-dow-row {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  background: var(--color-border-light);
  border-bottom: 1px solid var(--color-border);
}

.calendar-dow {
  text-align: center;
  padding: 0.45rem 0;
  font-size: 0.78rem;
  font-weight: 700;
  color: var(--color-text-muted);
}

.dow-sun { color: var(--color-danger); }
.dow-sat { color: var(--color-info); }

.calendar-week {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  border-bottom: 1px solid var(--color-border);
}

.calendar-week:last-child {
  border-bottom: none;
}

.calendar-cell {
  min-width: 0;
  min-height: 68px;
  padding: 0.35rem 0.4rem;
  border-right: 1px solid var(--color-border);
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  background: var(--color-bg-card);
}

.calendar-cell:last-child {
  border-right: none;
}

.cell-out {
  background: var(--color-bg-subtle);
}

.cell-has-data {
  background: #fafbff;
}

.cell-day-num {
  font-size: 0.85rem;
  font-weight: 700;
  color: var(--color-text-secondary);
  line-height: 1;
  width: 22px;
  height: 22px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  flex-shrink: 0;
}

.cell-today .cell-day-num {
  background: var(--theme-color);
  color: #fff;
}

.cell-sun .cell-day-num { color: var(--color-danger); }
.cell-sat .cell-day-num { color: var(--color-info); }
.cell-today .cell-day-num { color: #fff; }

.cell-amounts {
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
  flex: 1;
  justify-content: flex-end;
}

.cell-expense,
.cell-income {
  font-size: 0.7rem;
  font-weight: 600;
  text-align: right;
  line-height: 1.3;
  white-space: nowrap;
  /* 列幅は固定なので、収まらない金額はセル内で切り詰める */
  overflow: hidden;
  text-overflow: clip;
}

.cell-expense { color: var(--color-danger); }
.cell-income  { color: var(--color-info); }

.invisible {
  visibility: hidden;
}

/* 月次推移 */
.trend-list {
  display: flex;
  flex-direction: column;
}

.trend-item {
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
  padding: 0.75rem 0;
  border-bottom: 1px solid var(--color-border-light);
}

.trend-item:first-child {
  padding-top: 0;
}

.trend-item:last-child {
  padding-bottom: 0;
  border-bottom: none;
}

.trend-meta {
  display: flex;
  justify-content: space-between;
  gap: 0.75rem;
}

.trend-month {
  font-size: 0.875rem;
  color: var(--color-text-secondary);
}

.trend-balance {
  font-size: 0.875rem;
  font-weight: 700;
}

.positive {
  color: var(--color-info);
}

.negative {
  color: var(--color-danger);
}

.trend-bars {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0.75rem;
  align-items: center;
}

.trend-value {
  font-size: 0.78rem;
  white-space: nowrap;
}

.income-text {
  color: var(--color-info);
}

.expense-text {
  color: var(--color-danger);
}

/* レスポンシブ */
@media (max-width: 900px) {
  .content-grid {
    grid-template-columns: 1fr;
  }

  .panel-card.wide {
    grid-column: span 1;
  }

  .panel-header {
    flex-direction: column;
    align-items: stretch;
  }

  .expense-tools {
    flex-direction: row;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-start;
  }
}

@media (max-width: 640px) {
  .summary-grid {
    grid-template-columns: 1fr 1fr;
  }

  .summary-item.balance {
    grid-column: 1 / -1;
  }

  .trend-bars {
    grid-template-columns: 1fr;
    gap: 0.25rem;
  }

  /* 狭い画面では「-9,800」程度がセルに収まるよう余白と文字を詰める */
  .calendar-cell {
    min-height: 60px;
    padding: 0.25rem 0.15rem;
  }

  .cell-day-num {
    font-size: 0.75rem;
    width: 20px;
    height: 20px;
  }

  .cell-expense,
  .cell-income {
    font-size: 0.6rem;
    letter-spacing: -0.02em;
  }
}
</style>
