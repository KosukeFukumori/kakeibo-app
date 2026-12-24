<template>
  <div class="search-view">
    <!-- コントロール行 -->
    <div class="controls-wrap">
      <div class="controls-row">
        <input
          v-model="query"
          type="text"
          class="search-input"
          :placeholder="searchMode === 'semantic' ? '意味で検索（例: 食事で使ったお店）...' : '取引を検索...'"
          @input="debouncedSearch"
        />
        <div class="search-mode-toggle">
          <button class="toggle-btn" :class="{ active: searchMode === 'keyword' }" @click="searchMode = 'keyword'; doSearch()">キーワード</button>
          <button class="toggle-btn" :class="{ active: searchMode === 'semantic' }" @click="searchMode = 'semantic'; doSearch()">意味</button>
        </div>
        <button class="filter-toggle-btn" @click="showFilters = !showFilters">
          <span class="filter-icon"><SlidersHorizontal :size="16" :stroke-width="1.75" /></span>
          フィルタ
          <span v-if="activeFilterCount > 0" class="filter-badge">{{ activeFilterCount }}</span>
        </button>
      </div>
      <!-- 意味検索しきい値コントロール -->
      <div v-if="searchMode === 'semantic'" class="threshold-row">
        <span class="threshold-label">類似度しきい値:</span>
        <input
          v-model.number="semanticThreshold"
          type="range"
          min="0.30"
          max="1.00"
          step="0.05"
          class="threshold-slider"
          @change="doSearch"
        />
        <span class="threshold-value">{{ semanticThreshold.toFixed(2) }}</span>
      </div>
      <div class="filter-bar">
        <FilterPanel
          v-if="showFilters"
          v-model="filterValues"
          :categories="masterStore.categories"
          :payment-methods="masterStore.paymentMethods"
          @change="doSearch"
        >
          <template #before>
            <select v-model="filterType" class="filter-select" @change="doSearch">
              <option value="">タイプ: すべて</option>
              <option value="expense">支出</option>
              <option value="income">収入</option>
            </select>
          </template>
          <template #after>
            <input
              v-model.number="amountMin"
              type="number"
              class="filter-select amount-input"
              placeholder="金額 下限"
              @change="doSearch"
            />
            <input
              v-model.number="amountMax"
              type="number"
              class="filter-select amount-input"
              placeholder="金額 上限"
              @change="doSearch"
            />
          </template>
        </FilterPanel>
      </div>
    </div>

    <!-- 結果 -->
    <LoadingSpinner v-if="loading" :label="searchMode === 'semantic' ? '意味検索中...' : '検索中...'" />
    <EmptyState
      v-else-if="hasSearched && results.length === 0"
      :icon="Search"
      message="該当する取引がありません"
      :hint="searchMode === 'keyword'
        ? 'キーワードを短くするか、フィルタを外すと見つかることがあります。言い回しが違う場合は「意味」検索もお試しください。'
        : '類似度のしきい値を下げると、より広く候補を探せます。'"
    >
      <button
        v-if="searchMode === 'keyword' && query.trim()"
        class="empty-action-btn secondary"
        @click="searchMode = 'semantic'; doSearch()"
      >「意味」で探す</button>
    </EmptyState>
    <ul v-else class="result-list">
      <li v-for="t in results" :key="t.id" class="result-item" @click="openEdit(t)">
        <div class="result-main">
          <span class="result-date">{{ formatDateFull(t.transaction_date) }}</span>
          <span class="result-desc">{{ t.description || '(メモなし)' }}</span>
          <div class="result-tags">
            <span v-if="t.category" class="tag">{{ t.category.name }}</span>
            <span v-if="t.payment_method" class="tag tag-method">{{
              t.payment_method.name
            }}</span>
          </div>
        </div>
        <span class="result-amount" :class="t.amount < 0 !== (t.type === 'income') ? 'expense' : t.type">
          {{ formatTransactionAmount(t.type, t.amount) }}
        </span>
      </li>
    </ul>

    <TransactionForm
      v-if="editTarget"
      :transaction="editTarget"
      @close="editTarget = null"
      @saved="onSaved"
      @deleted="onSaved"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Search, SlidersHorizontal } from '@lucide/vue'

import TransactionForm from '@/components/transaction/TransactionForm.vue'
import FilterPanel from '@/components/transaction/FilterPanel.vue'
import LoadingSpinner from '@/components/common/LoadingSpinner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import type { FilterValues } from '@/components/transaction/FilterPanel.vue'
import { formatTransactionAmount } from '@/utils/format'
import { searchTransactions, searchTransactionsSemantic } from '@/api/transactions'
import { useAccountStore } from '@/stores/account'
import { useMasterStore } from '@/stores/master'
import { useTransactionStore } from '@/stores/transactions'
import type { TransactionResponse } from '@/types'

const accountStore = useAccountStore()
const masterStore = useMasterStore()
const transactionStore = useTransactionStore()

const query = ref('')
const searchMode = ref<'keyword' | 'semantic'>('keyword')
const filterType = ref<'' | 'income' | 'expense'>('')
const filterValues = ref<FilterValues>({ category: '', paymentMethod: '', status: '' })
const amountMin = ref<number | undefined>(undefined)
const amountMax = ref<number | undefined>(undefined)
const semanticThreshold = ref(0.60)
const showFilters = ref(false)
const loading = ref(false)
const hasSearched = ref(false)
const results = ref<TransactionResponse[]>([])
const editTarget = ref<TransactionResponse | null>(null)

const activeFilterCount = computed(() => {
  let count = 0
  if (filterType.value) count++
  if (filterValues.value.category) count++
  if (filterValues.value.paymentMethod) count++
  if (filterValues.value.status) count++
  if (amountMin.value !== undefined && amountMin.value !== null) count++
  if (amountMax.value !== undefined && amountMax.value !== null) count++
  return count
})

let debounceTimer: ReturnType<typeof setTimeout> | null = null

function formatDateFull(dateStr: string): string {
  if (!dateStr) return ''
  const parts = dateStr.split('-')
  const year = parts[0]
  const month = parts[1]
  const day = parts[2]
  if (!year || !month || !day) return dateStr
  return `${year}/${parseInt(month)}/${parseInt(day)}`
}

function debouncedSearch(): void {
  if (debounceTimer !== null) {
    clearTimeout(debounceTimer)
  }
  debounceTimer = setTimeout(() => {
    doSearch()
  }, 300)
}

// 「元に戻す」など画面外で取引が変わったら再取得する
watch(() => transactionStore.changeRevision, () => {
  if (hasSearched.value) doSearch()
})

async function doSearch(): Promise<void> {
  // セマンティック検索モード
  if (searchMode.value === 'semantic') {
    const q = query.value.trim()
    if (!q) {
      results.value = []
      hasSearched.value = false
      return
    }
    loading.value = true
    hasSearched.value = true
    try {
      results.value = await searchTransactionsSemantic(accountStore.currentAccountId!, q, 50, semanticThreshold.value)
      // クライアント側でフィルタ適用
      if (filterType.value) results.value = results.value.filter(t => t.type === filterType.value)
      if (filterValues.value.category) results.value = results.value.filter(t => t.category?.id === filterValues.value.category)
      if (filterValues.value.paymentMethod) results.value = results.value.filter(t => t.payment_method?.id === filterValues.value.paymentMethod)
      if (filterValues.value.status) results.value = results.value.filter(t => t.status === filterValues.value.status)
      if (amountMin.value !== undefined && amountMin.value !== null) results.value = results.value.filter(t => Math.abs(t.amount) >= amountMin.value!)
      if (amountMax.value !== undefined && amountMax.value !== null) results.value = results.value.filter(t => Math.abs(t.amount) <= amountMax.value!)
    } finally {
      loading.value = false
    }
    return
  }

  // キーワード検索モード
  const params: {
    q?: string
    amount_min?: number
    amount_max?: number
    type?: 'income' | 'expense'
    category_id?: string
    payment_method_id?: string
    status?: 'pending' | 'confirmed'
    limit?: number
  } = { limit: 50 }

  if (query.value.trim()) {
    params.q = query.value.trim()
  }
  if (amountMin.value !== undefined && amountMin.value !== null) {
    params.amount_min = amountMin.value
  }
  if (amountMax.value !== undefined && amountMax.value !== null) {
    params.amount_max = amountMax.value
  }
  if (filterType.value) {
    params.type = filterType.value
  }
  if (filterValues.value.category) {
    params.category_id = filterValues.value.category
  }
  if (filterValues.value.paymentMethod) {
    params.payment_method_id = filterValues.value.paymentMethod
  }
  if (filterValues.value.status) {
    params.status = filterValues.value.status as 'pending' | 'confirmed'
  }

  // 何も条件がなければ検索しない
  if (!params.q && params.amount_min === undefined && params.amount_max === undefined && !params.type && !params.category_id && !params.payment_method_id && !params.status) {
    results.value = []
    hasSearched.value = false
    return
  }

  loading.value = true
  hasSearched.value = true
  try {
    results.value = await searchTransactions(accountStore.currentAccountId!, params)
  } finally {
    loading.value = false
  }
}

function openEdit(t: TransactionResponse): void {
  editTarget.value = t
}

async function onSaved(): Promise<void> {
  editTarget.value = null
  await doSearch()
}
</script>

<style scoped>
.search-view {
  padding: 1rem;
  max-width: 800px;
  margin: 0 auto;
}

/* --- コントロール --- */
.controls-wrap {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}

.search-mode-toggle {
  display: flex;
  flex-shrink: 0;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid #e5e7eb;
  background: #f9fafb;
}

.toggle-btn {
  padding: 0.5rem 0.75rem;
  font-size: 0.8rem;
  font-weight: 600;
  border: none;
  background: transparent;
  color: #6b7280;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
  white-space: nowrap;
}

.toggle-btn.active {
  background: var(--theme-color);
  color: #fff;
}

.controls-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}

/* スマホ: 入力ボックスが全幅 → トグルとフィルタが2行目に */
.search-input {
  flex: 1 1 100%;
  min-width: 0;
  box-sizing: border-box;
  padding: 0.5rem 0.75rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  font-size: 0.9rem;
  outline: none;
  transition: border-color 0.2s;
  background: #fff;
  color: #111827;
}

.search-input:focus {
  border-color: var(--theme-color);
  box-shadow: 0 0 0 2px rgba(99, 102, 241, 0.12);
}

.search-mode-toggle,
.filter-toggle-btn {
  flex-shrink: 0;
}

@media (min-width: 600px) {
  .controls-row {
    flex-wrap: nowrap;
  }
  .search-input {
    flex: 1 1 auto;
  }
}

.filter-toggle-btn {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 0.5rem 0.75rem;
  font-size: 0.8rem;
  font-weight: 600;
  background: #fff;
  color: #374151;
  cursor: pointer;
  white-space: nowrap;
  transition: background 0.15s;
}

.filter-toggle-btn:hover {
  background: #f3f4f6;
}

.filter-icon {
  display: inline-flex;
  align-items: center;
}

.filter-badge {
  background: var(--theme-color);
  color: #fff;
  font-size: 0.65rem;
  font-weight: 700;
  border-radius: 10px;
  padding: 0.1rem 0.4rem;
  min-width: 1.1rem;
  text-align: center;
  line-height: 1.2;
}

.filter-bar {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}


.threshold-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.4rem 0;
}

.threshold-label {
  font-size: 0.8rem;
  color: #6b7280;
  white-space: nowrap;
}

.threshold-slider {
  flex: 1;
  accent-color: var(--theme-color);
  cursor: pointer;
}

.threshold-value {
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--theme-color);
  min-width: 2.5rem;
  text-align: right;
}

.filter-select {
  flex: 1;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 0.5rem 0.625rem;
  font-size: 0.8rem;
  background: #fff;
  color: #374151;
  outline: none;
}

.filter-select:focus {
  border-color: var(--theme-color);
}

.amount-input {
  min-width: 0;
}

/* --- 結果 --- */
.result-list {
  list-style: none;
  margin: 0;
  padding: 0;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  overflow: hidden;
}

.result-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.65rem 0.875rem;
  border-bottom: 1px solid #f3f4f6;
  cursor: pointer;
  transition: background 0.15s;
  gap: 0.5rem;
}

.result-item:last-child {
  border-bottom: none;
}

.result-item:hover {
  background: #f9fafb;
}

.result-main {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  min-width: 0;
}

.result-date {
  font-size: 0.75rem;
  color: #9ca3af;
}

.result-desc {
  font-size: 0.9rem;
  color: #111827;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.result-tags {
  display: flex;
  gap: 0.3rem;
  flex-wrap: wrap;
}

.tag {
  font-size: 0.7rem;
  padding: 0.1rem 0.45rem;
  border-radius: 4px;
  background: #e5e7eb;
  color: #374151;
}

.tag-method {
  background: #dbeafe;
  color: #1d4ed8;
}

.result-amount {
  font-size: 0.9rem;
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
}

.result-amount.expense {
  color: #dc2626;
}

.result-amount.income {
  color: #16a34a;
}
</style>
