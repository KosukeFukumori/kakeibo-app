<template>
  <div class="receipt-items-view">
    <h2 class="page-title">レシート明細一覧</h2>

    <!-- コントロール行 -->
    <div class="controls-wrap">
      <div class="controls-row">
        <!-- ビュー切り替え -->
        <div class="view-toggle">
          <button class="toggle-btn" :class="{ active: viewMode === 'flat' }" @click="viewMode = 'flat'">明細一覧</button>
          <button class="toggle-btn" :class="{ active: viewMode === 'aggregated' }" @click="viewMode = 'aggregated'">商品集計</button>
        </div>
      </div>
      <div class="filter-panel">
        <div class="search-wrap">
          <input
            v-model="searchQuery"
            type="text"
            class="filter-select search-input"
            placeholder="商品名で検索..."
          />
          <button
            v-if="searchQuery"
            class="search-clear-btn"
            @click="clearFilters"
            aria-label="検索をクリア"
          ><X :size="14" :stroke-width="1.75" /></button>
        </div>
        <select v-model="sortKey" class="filter-select">
          <option v-for="opt in sortOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
        </select>
      </div>
    </div>

    <!-- 集計サマリー -->
    <div v-if="!loading && summaryCount > 0" class="summary-bar">
      <span class="summary-label">{{ summaryLabel }}</span>
      <span class="summary-sep">·</span>
      <span class="summary-total">合計 ¥{{ summaryAmount.toLocaleString() }}</span>
    </div>

    <LoadingSpinner v-if="loading" />
    <div v-else-if="searching" class="searching-indicator">検索中...</div>
    <EmptyState v-else-if="entries.length === 0 && !searchQuery" :icon="ReceiptText" message="レシートはまだ登録されていません" />

    <!-- ===== 明細一覧（フラット） ===== -->
    <template v-else-if="viewMode === 'flat'">
      <EmptyState v-if="flatItems.length === 0 && !searchQuery" :icon="ReceiptText" message="この月はまだアイテムが読み取れていません" />
      <EmptyState v-else-if="filteredItems.length === 0" :icon="Search" :message="`「${searchQuery}」に一致する明細がありません`" />
      <div v-else class="items">
        <div
          v-for="row in filteredItems"
          :key="row.item.id"
          class="item-card"
        >
          <div class="item-main">
            <span class="item-name">{{ row.item.name }}</span>
            <div class="item-price-area">
              <span class="item-amount">¥{{ row.item.amount.toLocaleString() }}</span>
              <span class="item-unit">（¥{{ (row.item.unit_price ?? row.item.amount).toLocaleString() }} × {{ row.item.quantity ?? 1 }}）</span>
            </div>
          </div>
          <div class="item-tx" @click="openTransaction(row.transactionId)">
            <div v-lazy-thumb="row.transactionId" class="item-tx-thumb">
              <img
                v-if="thumbUrls[row.transactionId]"
                :src="thumbUrls[row.transactionId]"
                alt=""
                class="tx-thumb"
              />
              <span v-else class="tx-thumb-placeholder"><ReceiptText :size="18" :stroke-width="1.5" /></span>
            </div>
            <span class="item-tx-date">{{ formatDate(row.transactionDate) }}</span>
            <span class="item-tx-desc">{{ row.description || '(メモなし)' }}</span>
            <span class="item-tx-total">¥{{ row.transactionAmount.toLocaleString() }}</span>
          </div>
        </div>
      </div>
    </template>

    <!-- ===== 商品集計 ===== -->
    <template v-else-if="viewMode === 'aggregated'">
      <EmptyState v-if="filteredAggregated.length === 0" :icon="Search" :message="`「${searchQuery}」に一致する商品がありません`" />
      <div v-else class="aggregated">
        <div
          v-for="(ag, idx) in filteredAggregated"
          :key="ag.name"
          class="ag-card"
        >
          <div class="ag-header" @click="toggleAgg(ag.name)">
            <span class="ag-rank">{{ idx + 1 }}</span>
            <span class="ag-name">{{ ag.name }}</span>
            <div class="ag-stats">
              <span class="ag-count">{{ ag.count }}回</span>
              <span class="ag-avg">avg ¥{{ Math.round(ag.avgAmount).toLocaleString() }}</span>
            </div>
            <span class="ag-toggle">
              <ChevronUp v-if="expandedAgg[ag.name]" :size="16" :stroke-width="1.75" />
              <ChevronDown v-else :size="16" :stroke-width="1.75" />
            </span>
          </div>
          <div v-if="expandedAgg[ag.name]" class="ag-txlist">
            <div
              v-for="tx in ag.transactions"
              :key="tx.txId"
              class="ag-tx-row"
              @click="openTransaction(tx.txId)"
            >
              <div v-lazy-thumb="tx.txId" class="ag-tx-thumb">
                <img
                  v-if="thumbUrls[tx.txId]"
                  :src="thumbUrls[tx.txId]"
                  alt=""
                  class="tx-thumb"
                />
                <span v-else class="tx-thumb-placeholder"><ReceiptText :size="18" :stroke-width="1.5" /></span>
              </div>
              <span class="ag-tx-date">{{ formatDate(tx.date) }}</span>
              <span class="ag-tx-desc">{{ tx.description || '(メモなし)' }}</span>
              <span class="ag-tx-amount">
                ¥{{ (tx.unit_price ?? tx.amount).toLocaleString() }} × {{ tx.quantity ?? 1 }}
              </span>
            </div>
          </div>
        </div>
      </div>
    </template>

    <!-- 無限スクロール センチネル -->
    <div ref="sentinel" class="scroll-sentinel" />
    <div v-if="loadingMore" class="loading-more">読み込み中...</div>

    <!-- 取引編集モーダル -->
    <TransactionForm
      v-if="editTarget"
      :transaction="editTarget"
      @close="closeForm"
      @saved="onTxSaved"
      @deleted="onTxSaved"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import type { DirectiveBinding } from 'vue'
import { ChevronDown, ChevronUp, ReceiptText, Search, X } from '@lucide/vue'

import { getReceiptImageUrl, listReceiptItems, searchReceiptItems } from '@/api/receipts'
import { getTransactionById } from '@/api/transactions'
import TransactionForm from '@/components/transaction/TransactionForm.vue'
import LoadingSpinner from '@/components/common/LoadingSpinner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import { useAccountStore } from '@/stores/account'
import { useTransactionStore } from '@/stores/transactions'
import type { ReceiptItemListEntry, TransactionResponse } from '@/types'
import { formatDate } from '@/utils/format'

interface FlatItem {
  item: {
    id: string
    name: string
    quantity: number | null
    unit_price: number | null
    amount: number
  }
  transactionId: string
  transactionDate: string
  description: string
  transactionAmount: number
}

interface AggregatedItem {
  name: string
  count: number
  totalAmount: number
  avgAmount: number
  latestDate: string
  transactions: Array<{
    txId: string
    date: string
    description: string
    amount: number
    unit_price: number | null
    quantity: number | null
  }>
}

const PAGE_SIZE = 20

const transactionStore = useTransactionStore()

const entries = ref<ReceiptItemListEntry[]>([])
const searchEntries = ref<ReceiptItemListEntry[]>([])
const searching = ref(false)
const loading = ref(false)
const loadingMore = ref(false)
const hasMore = ref(true)
const fetchOffset = ref(0)
const searchQuery = ref('')
const viewMode = ref<'flat' | 'aggregated'>('flat')
const sortKey = ref('date-desc')
const editTarget = ref<TransactionResponse | null>(null)
const sentinel = ref<HTMLElement | null>(null)

// 検索クエリ変更時にサーバーサイド検索を実行
let searchTimer: ReturnType<typeof setTimeout> | null = null
watch(searchQuery, (q) => {
  if (searchTimer) clearTimeout(searchTimer)
  if (!q.trim()) {
    searchEntries.value = []
    searching.value = false
    return
  }
  searching.value = true
  searchTimer = setTimeout(() => void executeSearch(q.trim()), 300)
})

async function executeSearch(q: string): Promise<void> {
  const accountId = accountStore.currentAccountId
  if (!accountId) return
  searching.value = true
  try {
    searchEntries.value = await searchReceiptItems(accountId, { q, limit: 50 })
  } catch {
    // 検索失敗時はクライアントサイドフィルタにフォールバック
    searchEntries.value = []
  } finally {
    searching.value = false
  }
}

// 表示に使用するエントリ（検索中はサーバー結果、それ以外は全件）
const activeEntries = computed(() => {
  if (searchQuery.value.trim()) return searchEntries.value
  return entries.value
})

function clearFilters(): void {
  searchQuery.value = ''
}

const accountStore = useAccountStore()

const expandedAgg = ref<Record<string, boolean>>({})

const thumbObjectUrls: string[] = []

const thumbUrls = ref<Record<string, string>>({})
const sortOptions = computed(() => {
  if (viewMode.value === 'aggregated') {
    return [
      { value: 'avg-desc', label: '平均単価 高い順' },
      { value: 'avg-asc', label: '平均単価 低い順' },
      { value: 'count-desc', label: '回数 多い順' },
      { value: 'count-asc', label: '回数 少ない順' },
      { value: 'latest-desc', label: '最近買った順' },
      { value: 'latest-asc', label: '古く買った順' },
      { value: 'name-asc', label: '商品名 A→Z' },
    ]
  }
  return [
    { value: 'date-desc', label: '日付 新しい順' },
    { value: 'date-asc', label: '日付 古い順' },
    { value: 'amount-desc', label: '金額 高い順' },
    { value: 'amount-asc', label: '金額 低い順' },
    { value: 'name-asc', label: '商品名 A→Z' },
    { value: 'name-desc', label: '商品名 Z→A' },
  ]
})

watch(viewMode, (mode) => {
  sortKey.value = mode === 'aggregated' ? 'latest-desc' : 'date-desc'
  if (mode === 'aggregated') void ensureAllLoaded()
})

async function ensureAllLoaded(): Promise<void> {
  // 初期ロード中なら完了を待つ
  if (loading.value) {
    await new Promise<void>((resolve) => {
      const stop = watch(loading, (v) => { if (!v) { stop(); resolve() } })
    })
  }
  // 残りのページを順次取得
  while (hasMore.value) await loadMore()
}

// --- ソートオプション（ビューモード別） ---
const flatItems = computed<FlatItem[]>(() => {
  const result: FlatItem[] = []
  for (const entry of activeEntries.value) {
    for (const item of entry.items) {
      result.push({
        item,
        transactionId: entry.transaction_id,
        transactionDate: entry.transaction_date,
        description: entry.description,
        transactionAmount: entry.amount,
      })
    }
  }
  return result
})

// --- 明細一覧: フィルタ + ソート ---
const filteredItems = computed(() => {
  const result = flatItems.value

  const sorted = [...result]
  switch (sortKey.value) {
    case 'date-desc': sorted.sort((a, b) => b.transactionDate.localeCompare(a.transactionDate) || b.item.amount - a.item.amount); break
    case 'date-asc':  sorted.sort((a, b) => a.transactionDate.localeCompare(b.transactionDate) || a.item.amount - b.item.amount); break
    case 'amount-desc': sorted.sort((a, b) => b.item.amount - a.item.amount); break
    case 'amount-asc':  sorted.sort((a, b) => a.item.amount - b.item.amount); break
    case 'name-asc':  sorted.sort((a, b) => a.item.name.localeCompare(b.item.name, 'ja')); break
    case 'name-desc': sorted.sort((a, b) => b.item.name.localeCompare(a.item.name, 'ja')); break
  }
  return sorted
})

// --- 商品集計 ---
const aggregatedItems = computed<AggregatedItem[]>(() => {
  const map = new Map<string, AggregatedItem & { unitPriceSum: number }>()
  for (const entry of activeEntries.value) {
    for (const item of entry.items) {
      // 単価が取得できている場合はそれを使い、なければ小計をそのまま使う
      const unitPrice = item.unit_price ?? item.amount
      const tx = { txId: entry.transaction_id, date: entry.transaction_date, description: entry.description, amount: item.amount, unit_price: item.unit_price, quantity: item.quantity }
      const existing = map.get(item.name)
      if (existing) {
        existing.count++
        existing.totalAmount += item.amount
        existing.unitPriceSum += unitPrice
        if (entry.transaction_date > existing.latestDate) existing.latestDate = entry.transaction_date
        existing.transactions.push(tx)
      } else {
        map.set(item.name, { name: item.name, count: 1, totalAmount: item.amount, unitPriceSum: unitPrice, avgAmount: 0, latestDate: entry.transaction_date, transactions: [tx] })
      }
    }
  }
  return Array.from(map.values()).map(({ unitPriceSum, count, ...rest }) => ({
    ...rest,
    count,
    avgAmount: unitPriceSum / count,
  }))
})

const filteredAggregated = computed(() => {
  const result = aggregatedItems.value

  const sorted = [...result]
  switch (sortKey.value) {
    case 'avg-desc':    sorted.sort((a, b) => b.avgAmount - a.avgAmount); break
    case 'avg-asc':     sorted.sort((a, b) => a.avgAmount - b.avgAmount); break
    case 'count-desc':  sorted.sort((a, b) => b.count - a.count); break
    case 'count-asc':   sorted.sort((a, b) => a.count - b.count); break
    case 'latest-desc': sorted.sort((a, b) => b.latestDate.localeCompare(a.latestDate)); break
    case 'latest-asc':  sorted.sort((a, b) => a.latestDate.localeCompare(b.latestDate)); break
    case 'name-asc':    sorted.sort((a, b) => a.name.localeCompare(b.name, 'ja')); break
  }
  return sorted
})

// --- サマリー ---
const summaryCount = computed(() => {
  if (viewMode.value === 'flat') return filteredItems.value.length
  return filteredAggregated.value.length
})

const summaryLabel = computed(() => {
  if (viewMode.value === 'flat') return `${filteredItems.value.length} アイテム`
  return `${filteredAggregated.value.length} 種類`
})

const summaryAmount = computed(() => {
  if (viewMode.value === 'flat') return filteredItems.value.reduce((sum, r) => sum + r.item.amount, 0)
  return filteredAggregated.value.reduce((sum, ag) => sum + ag.totalAmount, 0)
})

function toggleAgg(name: string): void {
  expandedAgg.value = { ...expandedAgg.value, [name]: !expandedAgg.value[name] }
}

async function openTransaction(txId: string): Promise<void> {
  const accountId = accountStore.currentAccountId
  if (!accountId) return
  try {
    editTarget.value = await getTransactionById(accountId, txId)
  } catch {
    // 取得失敗時は無視
  }
}

function closeForm(): void {
  editTarget.value = null
}

// 「元に戻す」など画面外で取引が変わったら再取得する
watch(() => transactionStore.changeRevision, () => fetchData())

async function onTxSaved(): Promise<void> {
  editTarget.value = null
  await fetchData()
}

function revokeAllThumbs(): void {
  for (const url of thumbObjectUrls) URL.revokeObjectURL(url)
  thumbObjectUrls.length = 0
  thumbUrls.value = {}
}

async function loadThumbnail(txId: string): Promise<void> {
  const accountId = accountStore.currentAccountId
  if (!accountId) return
  const url = getReceiptImageUrl(accountId, txId, true)
  try {
    const token = localStorage.getItem('access_token')
    const resp = await fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
    if (!resp.ok) return
    const blob = await resp.blob()
    const objUrl = URL.createObjectURL(blob)
    thumbObjectUrls.push(objUrl)
    thumbUrls.value = { ...thumbUrls.value, [txId]: objUrl }
  } catch {
    // サムネイル取得失敗は無視
  }
}

async function loadMore(): Promise<void> {
  if (!hasMore.value || loadingMore.value || loading.value) return
  const accountId = accountStore.currentAccountId
  if (!accountId) return
  loadingMore.value = true
  try {
    const newEntries = await listReceiptItems(accountId, { offset: fetchOffset.value, limit: PAGE_SIZE })
    if (newEntries.length < PAGE_SIZE) hasMore.value = false
    const existingIds = new Set(entries.value.map((e) => e.transaction_id))
    const deduped = newEntries.filter((e) => !existingIds.has(e.transaction_id))
    entries.value = [...entries.value, ...deduped]
    fetchOffset.value += newEntries.length
  } finally {
    loadingMore.value = false
  }
}

async function fetchData(): Promise<void> {
  const accountId = accountStore.currentAccountId
  if (!accountId) return
  loading.value = true
  fetchOffset.value = 0
  hasMore.value = true
  revokeAllThumbs()
  expandedAgg.value = {}
  entries.value = []
  try {
    const newEntries = await listReceiptItems(accountId, { offset: 0, limit: PAGE_SIZE })
    if (newEntries.length < PAGE_SIZE) hasMore.value = false
    entries.value = newEntries
    fetchOffset.value = newEntries.length
  } finally {
    loading.value = false
  }
}

let scrollObserver: IntersectionObserver | null = null
let thumbObserver: IntersectionObserver | null = null

// サムネイルのlazy読み込みディレクティブ
const vLazyThumb = {
  mounted(el: HTMLElement, binding: DirectiveBinding<string>) {
    el.dataset.txId = binding.value
    thumbObserver?.observe(el)
  },
  unmounted(el: HTMLElement) {
    thumbObserver?.unobserve(el)
  },
}

onMounted(() => {
  thumbObserver = new IntersectionObserver((observerEntries) => {
    for (const entry of observerEntries) {
      if (entry.isIntersecting) {
        const txId = (entry.target as HTMLElement).dataset.txId
        if (txId && !thumbUrls.value[txId]) void loadThumbnail(txId)
        thumbObserver?.unobserve(entry.target)
      }
    }
  }, { rootMargin: '100px' })

  fetchData()
  scrollObserver = new IntersectionObserver(
    (observerEntries) => { if (observerEntries[0]?.isIntersecting) loadMore() },
    { rootMargin: '200px' },
  )
  if (sentinel.value) scrollObserver.observe(sentinel.value)
})

onUnmounted(() => {
  scrollObserver?.disconnect()
  thumbObserver?.disconnect()
  revokeAllThumbs()
})
</script>

<style scoped>
.receipt-items-view {
  max-width: 720px;
  margin: 0 auto;
  padding: 1rem;
}

.page-title {
  font-size: 1.2rem;
  font-weight: 700;
  margin: 0 0 1rem;
  color: #111827;
}

/* --- コントロール --- */
.controls-wrap {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin-bottom: 0.5rem;
}

.controls-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

/* --- ビュートグル --- */
.view-toggle {
  display: flex;
  flex: 1;
  min-width: 0;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid #e5e7eb;
  background: #f9fafb;
}

.toggle-btn {
  flex: 1;
  padding: 0.5rem;
  font-size: 0.8rem;
  font-weight: 600;
  border: none;
  background: transparent;
  color: #6b7280;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}

.toggle-btn.active {
  background: var(--theme-color, #6366f1);
  color: #fff;
}

.filter-panel {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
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

.search-wrap {
  position: relative;
  flex: 1;
  display: flex;
}

.search-input {
  width: 100%;
  padding-right: 2rem;
}

.search-clear-btn {
  position: absolute;
  right: 0.5rem;
  top: 50%;
  transform: translateY(-50%);
  display: inline-flex;
  align-items: center;
  border: none;
  background: transparent;
  color: #9ca3af;
  cursor: pointer;
  padding: 0;
  line-height: 1;
  transition: color 0.15s;
}

.search-clear-btn:hover {
  color: #374151;
}

.searching-indicator {
  text-align: center;
  padding: 2rem;
  color: #6b7280;
  font-size: 0.9rem;
}

@media (min-width: 600px) {
  .filter-panel {
    flex-direction: row;
  }
}

/* --- サマリー --- */
.summary-bar {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.35rem 0;
  margin-bottom: 4px;
}

.summary-label {
  font-size: 0.75rem;
  color: #6b7280;
}

.summary-sep {
  color: #d1d5db;
}

.summary-total {
  font-size: 0.8rem;
  font-weight: 600;
  color: #374151;
}


/* --- アイテムカード --- */
.items {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.item-card {
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  overflow: hidden;
}

/* 商品行（メイン） */
.item-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px 6px;
  gap: 8px;
}

.item-name {
  font-size: 0.92rem;
  font-weight: 600;
  color: #111827;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-price-area {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.item-unit {
  font-size: 0.75rem;
  color: #9ca3af;
  white-space: nowrap;
}

.item-amount {
  font-size: 0.92rem;
  font-weight: 700;
  color: #111827;
}

/* 取引情報行（サブ） */
.item-tx {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px 10px;
  cursor: pointer;
  transition: background 0.15s;
  border-radius: 0 0 10px 10px;
}

.item-tx:hover {
  background: #f9fafb;
}

.item-tx-thumb {
  flex-shrink: 0;
  width: 28px;
  height: 28px;
  border-radius: 4px;
  overflow: hidden;
  background: #f3f4f6;
  display: flex;
  align-items: center;
  justify-content: center;
}

.tx-thumb {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.tx-thumb-placeholder {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #9ca3af;
}

.item-tx-date {
  font-size: 0.75rem;
  color: #9ca3af;
  white-space: nowrap;
  min-width: 2.6em;
  font-variant-numeric: tabular-nums;
}

.item-tx-desc {
  font-size: 0.8rem;
  color: #6b7280;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-tx-total {
  font-size: 0.78rem;
  color: #9ca3af;
  white-space: nowrap;
}

/* --- 商品集計 --- */
.aggregated {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ag-card {
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  overflow: hidden;
}

.ag-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  cursor: pointer;
  transition: background 0.15s;
}

.ag-header:hover {
  background: #f9fafb;
}

.ag-rank {
  flex-shrink: 0;
  width: 20px;
  font-size: 0.75rem;
  font-weight: 700;
  color: #9ca3af;
  text-align: center;
}

.ag-name {
  flex: 1;
  font-size: 0.9rem;
  font-weight: 600;
  color: #111827;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ag-stats {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.ag-count {
  font-size: 0.75rem;
  color: #9ca3af;
  background: #f3f4f6;
  border-radius: 4px;
  padding: 2px 6px;
}

.ag-avg {
  font-size: 0.92rem;
  font-weight: 700;
  color: #111827;
}

.ag-toggle {
  display: inline-flex;
  align-items: center;
  color: #9ca3af;
  flex-shrink: 0;
}

.ag-txlist {
  border-top: 1px solid #f3f4f6;
  padding: 6px 12px 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.ag-tx-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s;
}

.ag-tx-row:hover {
  background: #f9fafb;
}

.ag-tx-thumb {
  flex-shrink: 0;
  width: 24px;
  height: 24px;
  border-radius: 4px;
  overflow: hidden;
  background: #f3f4f6;
  display: flex;
  align-items: center;
  justify-content: center;
}

.ag-tx-date {
  font-size: 0.75rem;
  color: #9ca3af;
  white-space: nowrap;
  min-width: 2.6em;
  font-variant-numeric: tabular-nums;
}

.ag-tx-desc {
  flex: 1;
  font-size: 0.82rem;
  color: #6b7280;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ag-tx-amount {
  font-size: 0.85rem;
  font-weight: 600;
  color: #111827;
  white-space: nowrap;
}

/* --- 無限スクロール --- */
.scroll-sentinel {
  height: 1px;
}

.loading-more {
  text-align: center;
  padding: 1rem;
  font-size: 0.85rem;
  color: #9ca3af;
}
</style>
