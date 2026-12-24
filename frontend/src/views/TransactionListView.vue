<template>
  <div class="transaction-list-view">
    <!-- ビュー切替・フィルター（通常フロー） -->
    <div class="controls-wrap">
      <div class="controls-row">
        <!-- 表示切り替え -->
        <div class="view-toggle">
          <button
            class="toggle-btn"
            :class="{ active: viewMode === 'transaction_date' }"
            @click="switchView('transaction_date')"
          >
            利用日ベース
          </button>
          <button
            class="toggle-btn"
            :class="{ active: viewMode === 'settlement' }"
            @click="switchView('settlement')"
          >
            口座変動ベース
          </button>
        </div>

        <!-- フィルター -->
        <button class="filter-toggle-btn" @click="showFilters = !showFilters">
          <span class="filter-icon"><SlidersHorizontal :size="16" :stroke-width="1.75" /></span>
          <span class="filter-btn-label">フィルタ</span>
          <span v-if="activeFilterCount > 0" class="filter-badge">{{ activeFilterCount }}</span>
        </button>
        <!-- 検索 -->
        <button class="search-nav-btn" aria-label="検索" @click="router.push('/search')"><Search :size="18" :stroke-width="1.75" /></button>
      </div>

      <div class="filter-bar">
        <FilterPanel
          v-if="showFilters"
          v-model="filterValues"
          :categories="masterStore.categories"
          :payment-methods="masterStore.paymentMethods"
        />
      </div>
    </div>

    <!-- ローディング -->
    <TransactionListSkeleton v-if="isLoading" />

    <ErrorRetry
      v-else-if="loadError"
      message="取引を読み込めませんでした"
      :retrying="isRetrying"
      @retry="retryLoad"
    />

    <template v-else>
      <!-- 利用日ベース表示 -->
      <div v-if="viewMode === 'transaction_date'" class="transactions-wrap">
        <div class="summary-bar">
          <span class="summary-label">{{ transactionsWithBalance.length }}件</span>
          <span class="summary-income">収入: {{ formatCurrency(totalIncome) }}</span>
          <span class="summary-expense">支出: {{ formatCurrency(totalExpense) }}</span>
        </div>

        <div class="list-card">
          <EmptyState
            v-if="transactionsWithBalance.length === 0"
            :icon="activeFilterCount > 0 ? SearchX : ClipboardList"
            :message="activeFilterCount > 0 ? '条件に一致する取引はありません' : `${formatMonth(currentMonth)}の取引はまだありません`"
          >
            <button v-if="activeFilterCount > 0" class="empty-action-btn secondary" @click="clearFilters">フィルタを解除</button>
            <button v-else class="empty-action-btn" @click="showForm = true"><Plus :size="14" :stroke-width="2" /> 取引を追加</button>
          </EmptyState>
          <TransactionList
            v-else
            :transactions="transactionsWithBalance"
            @edit="openEditForm"
            @reordered="loadData(true)"
          />
        </div>
      </div>

      <!-- 口座変動ベース表示 -->
      <div v-else class="settlements-wrap">
        <div class="summary-bar">
          <span class="summary-balance-group">
            <span class="summary-balance-item">
              <span class="summary-balance-label">月初残高:</span>
              <span class="summary-balance-value">{{ formatCurrency(transactionStore.monthStartBalance) }}</span>
            </span>
            <span class="summary-balance-item">
              <span class="summary-balance-label">月末残高:</span>
              <span class="summary-balance-value">{{ formatCurrency(settlementMonthEndBalance) }}</span>
            </span>
          </span>
        </div>

        <div class="list-card">
          <EmptyState
            v-if="localSettlementGroups.length === 0"
            :icon="activeFilterCount > 0 ? SearchX : ClipboardList"
            :message="activeFilterCount > 0 ? '条件に一致する取引はありません' : `${formatMonth(currentMonth)}に口座が動く取引はまだありません`"
          >
            <button v-if="activeFilterCount > 0" class="empty-action-btn secondary" @click="clearFilters">フィルタを解除</button>
            <button v-else class="empty-action-btn" @click="showForm = true"><Plus :size="14" :stroke-width="2" /> 取引を追加</button>
          </EmptyState>
          <template v-for="sgItem in settlementDisplayGroups" :key="sgItem.kind === 'divider' ? 'today-divider' : sgItem.group.date">
            <!-- 本日セパレーター -->
            <div v-if="sgItem.kind === 'divider'" class="today-divider">
              <span class="today-divider-label">本日</span>
            </div>

            <!-- 通常グループ -->
            <template v-else>
              <!-- モバイル用日付ヘッダー（PC では非表示） -->
              <div class="sg-date-header">{{ formatSettlementDay(sgItem.group.date) }}</div>

              <draggable
                v-model="sgItem.group.items"
                :item-key="(item: SettlementViewItemWithBalance) => item.is_card_group ? item.payment_method_id : item.transaction_id"
                handle=".handle-col"
                :animation="150"
                :delay="200"
                :delay-on-touch-only="true"
                @end="onSettlementSortEnd(sgItem.group)"
              >
                <template #item="{ element: item, index: idx }">
                  <div class="sg-wrapper">
                    <SettlementGroupComponent
                      :item="item"
                      :is-first-of-date="idx === 0"
                      :default-expanded="item.settlement_period_id === expandSettlementId"
                      @edit="openEditSettlementForm"
                      @edit-detail="openEditDetailForm"
                      @date-changed="loadData(true)"
                    />
                  </div>
                </template>
              </draggable>
            </template>
          </template>
        </div>
      </div>
    </template>

    <!-- 取引フォームモーダル -->
    <TransactionForm
      v-if="showForm"
      :transaction="editTarget"
      @close="closeForm"
      @saved="onSaved"
      @deleted="onDeleted"
      @cancel-changed="onCancelChanged"
    />

    <!-- FAB 追加ボタン -->
    <button class="fab-add" aria-label="取引を追加" @click="showForm = true"><Plus :size="24" :stroke-width="2" /></button>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { ClipboardList, Plus, Search, SearchX, SlidersHorizontal } from '@lucide/vue'
import draggable from 'vuedraggable'

import { useRoute, useRouter } from 'vue-router'
import { useMasterStore } from '@/stores/master'
import { useTransactionStore } from '@/stores/transactions'
import { useAccountStore } from '@/stores/account'
import TransactionList from '@/components/transaction/TransactionList.vue'
import SettlementGroupComponent from '@/components/transaction/SettlementGroup.vue'
import TransactionForm from '@/components/transaction/TransactionForm.vue'
import FilterPanel from '@/components/transaction/FilterPanel.vue'
import TransactionListSkeleton from '@/components/transaction/TransactionListSkeleton.vue'
import ErrorRetry from '@/components/common/ErrorRetry.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import { useToast } from '@/stores/toast'
import type { FilterValues } from '@/components/transaction/FilterPanel.vue'
import { getTransactionById, reorderSettlementTransactions } from '@/api/transactions'
import { formatCurrency, formatMonth, toMonthStr } from '@/utils/format'
import { highlightTransaction } from '@/utils/highlightTransaction'
import type {
  SettlementGroupItem,
  SettlementViewItem,
  SettlementViewItemWithBalance,
  TransactionResponse,
  TransactionWithBalance,
} from '@/types'

const route = useRoute()
const router = useRouter()
const masterStore = useMasterStore()
const transactionStore = useTransactionStore()
const accountStore = useAccountStore()

function isValidMonth(s: unknown): s is string {
  return typeof s === 'string' && /^\d{4}-\d{2}$/.test(s)
}

// URLクエリから月を算出（なければ現在月）
const currentMonth = computed(() =>
  isValidMonth(route.query.month) ? route.query.month : toMonthStr(new Date()),
)

// URLクエリからビューモードを初期化（なければ利用日ベース）
const viewMode = ref<'transaction_date' | 'settlement'>(
  route.query.view === 'settlement' ? 'settlement' : 'transaction_date',
)
// URLクエリで指定された settlement_period_id を自動展開する（ホームからの遷移用）
const expandSettlementId = computed(() =>
  typeof route.query.expand === 'string' ? route.query.expand : null,
)
const isLoading = ref(false)
const loadError = ref(false)
const isRetrying = ref(false)
const toast = useToast()
const showForm = ref(false)
const editTarget = ref<TransactionResponse | null>(null)

const filterValues = ref<FilterValues>({ category: '', paymentMethod: '', status: '' })
const showFilters = ref(false)

const activeFilterCount = computed(() => {
  let count = 0
  if (filterValues.value.category) count++
  if (filterValues.value.paymentMethod) count++
  if (filterValues.value.status) count++
  return count
})

function clearFilters(): void {
  filterValues.value = { category: '', paymentMethod: '', status: '' }
}

async function switchView(mode: 'transaction_date' | 'settlement'): Promise<void> {
  viewMode.value = mode
  router.replace({ query: { ...route.query, view: mode } })
  await loadData()
}

/** 表示モードに応じて当月の取引を取得する */
async function fetchCurrentView(): Promise<void> {
  if (viewMode.value === 'transaction_date') {
    await transactionStore.fetchByDate(currentMonth.value)
  } else {
    await transactionStore.fetchBySettlement(currentMonth.value)
  }
}

// silent=true のとき isLoading を変えない（展開状態・スクロール位置を保持するため）
async function loadData(silent = false): Promise<void> {
  if (!silent) isLoading.value = true
  try {
    await fetchCurrentView()
    loadError.value = false
  } catch {
    if (silent) {
      // 表示中の一覧は残し、更新に失敗したことだけ伝える
      toast('一覧の更新に失敗しました。時間をおいて再度お試しください', 'error')
    } else {
      loadError.value = true
    }
  } finally {
    if (!silent) isLoading.value = false
  }
}

/** 再読み込みボタン: スケルトンに戻さず、失敗時はエラー表示のまま残す */
async function retryLoad(): Promise<void> {
  isRetrying.value = true
  try {
    await fetchCurrentView()
    loadError.value = false
  } catch {
    // エラー表示を維持する
  } finally {
    isRetrying.value = false
  }
}

// 月変更時に再取得
watch(currentMonth, () => {
  loadData()
})

// 「元に戻す」など画面外で取引が変わったら再取得する
watch(() => transactionStore.changeRevision, () => loadData(true))

// フィルタリング（利用日ベース）
const filteredTransactions = computed<TransactionResponse[]>(() => {
  let txs = transactionStore.transactions
  if (filterValues.value.category) {
    txs = txs.filter((t) => t.category_id === filterValues.value.category)
  }
  if (filterValues.value.paymentMethod) {
    txs = txs.filter((t) => t.payment_method_id === filterValues.value.paymentMethod)
  }
  if (filterValues.value.status === 'pending') {
    txs = txs.filter((t) => t.status === 'pending')
  }
  return txs
})

// 利用日ベース: 当月支出累計付き（降順で届いているので逆順で累積計算、キャンセル済みは除外）
const transactionsWithBalance = computed<TransactionWithBalance[]>(() => {
  const ascTxs = [...filteredTransactions.value].reverse()
  let runningExpense = 0
  const result: TransactionWithBalance[] = []
  for (const tx of ascTxs) {
    if (tx.type === 'expense' && !tx.cancelled_at) runningExpense += tx.amount
    result.push({ ...tx, running_balance: runningExpense })
  }
  return result.reverse()
})

// フィルタリング（口座変動ベース）
const filteredSettlementItems = computed<SettlementViewItem[]>(() => {
  let items = transactionStore.settlementItems
  if (filterValues.value.paymentMethod) {
    items = items.filter((item) => {
      if (item.is_card_group) {
        return item.payment_method_id === filterValues.value.paymentMethod
      }
      return item.payment_method_id === filterValues.value.paymentMethod || !filterValues.value.paymentMethod
    })
  }
  if (filterValues.value.status === 'pending') {
    items = items.filter((item) => {
      if (item.is_card_group) return item.items.some((i) => i.status === 'pending')
      return item.status === 'pending'
    })
  }
  return items
})

// 口座変動ベース: running_balance 付き（降順で届くので逆順で累積計算し戻す）
// カードグループはbackendでキャンセル分除外済み、個別取引はcancelled_atで除外
// プリペイド支払い方法は口座残高に影響しない
const settlementItemsWithBalance = computed<SettlementViewItemWithBalance[]>(() => {
  const monthStart = transactionStore.monthStartBalance
  const ascItems = [...filteredSettlementItems.value].reverse()
  let running = monthStart
  const result: SettlementViewItemWithBalance[] = []
  for (const item of ascItems) {
    const isCancelled = !item.is_card_group && !!item.cancelled_at
    const isPrepaid = item.payment_method_type === 'prepaid'
    if (!isCancelled && !isPrepaid) {
      if (item.type === 'income') running += item.amount
      else running -= item.amount
    }
    result.push({ ...item, running_balance: running })
  }
  return result.reverse()
})

// 口座変動ベース: 月末残高（先頭グループの先頭アイテム = 最後の取引後の残高）
const settlementMonthEndBalance = computed(() => {
  const first = localSettlementGroups.value[0]?.items[0]
  return first?.running_balance ?? transactionStore.monthStartBalance
})

// 口座変動ベース: display_date でグループ化したローカルコピー（DnD 即時反映用）
type SettlementGroup = { date: string; items: SettlementViewItemWithBalance[] }

function buildSettlementGroups(items: SettlementViewItemWithBalance[]): SettlementGroup[] {
  const groups: SettlementGroup[] = []
  for (const item of items) {
    const last = groups[groups.length - 1]
    if (!last || last.date !== item.display_date) {
      groups.push({ date: item.display_date, items: [item] })
    } else {
      last.items.push(item)
    }
  }
  return groups
}

const localSettlementGroups = ref<SettlementGroup[]>([])
watch(
  settlementItemsWithBalance,
  (newVal) => {
    localSettlementGroups.value = buildSettlementGroups(newVal)
  },
  { immediate: true },
)

type SettlementDisplayGroup =
  | { kind: 'group'; group: SettlementGroup }
  | { kind: 'divider' }

const settlementDisplayGroups = computed<SettlementDisplayGroup[]>(() => {
  const now = new Date()
  const todayStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`

  const hasFuture = localSettlementGroups.value.some((g) => g.date > todayStr)
  const hasPast = localSettlementGroups.value.some((g) => g.date <= todayStr)

  if (!hasFuture || !hasPast) {
    return localSettlementGroups.value.map((g) => ({ kind: 'group' as const, group: g }))
  }

  const result: SettlementDisplayGroup[] = []
  let dividerInserted = false
  for (const group of localSettlementGroups.value) {
    if (!dividerInserted && group.date <= todayStr) {
      result.push({ kind: 'divider' })
      dividerInserted = true
    }
    result.push({ kind: 'group', group })
  }
  return result
})

async function onSettlementSortEnd(group: SettlementGroup): Promise<void> {
  try {
    await reorderSettlementTransactions(accountStore.currentAccountId!, {
      items: group.items.map((item, i) => ({
        settlement_period_id: item.is_card_group ? (item.settlement_period_id ?? null) : null,
        transaction_id: item.is_card_group ? null : (item.transaction_id ?? null),
        sort_order: i,
      })),
    })
    await loadData(true)
  } catch {
    localSettlementGroups.value = buildSettlementGroups(settlementItemsWithBalance.value)
  }
}

function formatSettlementDay(dateStr: string): string {
  const day = parseInt(dateStr.split('-')[2] ?? '1', 10)
  return `${day}日`
}

const totalIncome = computed(() =>
  filteredTransactions.value
    .filter((t) => t.type === 'income' && !t.cancelled_at && t.payment_method?.type !== 'prepaid')
    .reduce((sum, t) => sum + t.amount, 0),
)

const totalExpense = computed(() =>
  filteredTransactions.value
    .filter((t) => t.type === 'expense' && !t.cancelled_at && t.payment_method?.type !== 'prepaid')
    .reduce((sum, t) => sum + t.amount, 0),
)

function openEditForm(tx: TransactionResponse): void {
  editTarget.value = tx
  showForm.value = true
}

function openEditSettlementForm(item: SettlementViewItem): void {
  if (!item.transaction_id || item.is_card_group) return
  openEditById(item.transaction_id)
}

async function openEditDetailForm(detail: SettlementGroupItem): Promise<void> {
  openEditById(detail.id)
}

async function openEditById(id: string): Promise<void> {
  const tx = await getTransactionById(accountStore.currentAccountId!, id)
  editTarget.value = tx
  showForm.value = true
}

function closeForm(): void {
  showForm.value = false
  editTarget.value = null
}

async function onSaved(saved: TransactionResponse): Promise<void> {
  closeForm()
  await loadData(true)
  await nextTick()
  if (!highlightTransaction(saved.id)) {
    // 別の月やフィルタ対象外に保存された場合、一覧に出ないので見失わないよう伝える
    toast(`「${saved.description || '取引'}」を保存しました（今の表示には含まれていません）`, 'success', 5000)
  }
}

function onDeleted(): void {
  loadData(true)
}

async function onCancelChanged(): Promise<void> {
  const id = editTarget.value?.id
  closeForm()
  await loadData(true)
  await nextTick()
  if (id) highlightTransaction(id)
}

onMounted(async () => {
  if (!masterStore.isLoaded) {
    await masterStore.fetchAll()
  }
  await loadData()
  // ナビバーからの追加リクエスト(?add=1)を処理
  if (route.query.add === '1') {
    showForm.value = true
    editTarget.value = null
    router.replace({ path: route.path, query: { ...route.query, add: undefined } })
  }
})

// ナビバーからの追加リクエストを監視（画面表示中に押された場合）
watch(() => route.query.add, (val) => {
  if (val === '1') {
    showForm.value = true
    editTarget.value = null
    router.replace({ path: route.path, query: { ...route.query, add: undefined } })
  }
})
</script>

<style scoped>
.transaction-list-view {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  position: relative;
  min-height: calc(100dvh - 56px - 60px - 2rem);
  padding-bottom: calc(env(safe-area-inset-bottom) + 5.5rem);
}

/* ビュー切替・フィルター（通常フロー） */
.controls-wrap {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.controls-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.fab-add {
  position: fixed;
  bottom: calc(env(safe-area-inset-bottom) + 4.5rem);
  right: 1.25rem;
  z-index: 100;
  width: 3.25rem;
  height: 3.25rem;
  aspect-ratio: 1 / 1;
  padding: 0;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--theme-color);
  color: #fff;
  border: none;
  font-size: 1.6rem;
  line-height: 1;
  font-weight: 400;
  cursor: pointer;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
  display: flex;
  align-items: center;
  justify-content: center;
  transition: opacity 0.2s, transform 0.15s;
}

.fab-add:hover {
  opacity: 0.88;
  transform: scale(1.06);
}

.fab-add:active {
  transform: scale(0.95);
}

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
  background: var(--theme-color);
  color: #fff;
}

.filter-bar {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.filter-toggle-btn {
  flex-shrink: 0;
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
  width: fit-content;
  transition: background 0.15s, border-color 0.15s;
}

.filter-toggle-btn:hover {
  background: #f3f4f6;
}

.filter-icon {
  display: inline-flex;
  align-items: center;
}

.filter-btn-label {
  display: none;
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

.search-nav-btn {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 0.5rem 0.65rem;
  font-size: 0.8rem;
  background: #fff;
  color: #374151;
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s;
}

.search-nav-btn:hover {
  background: #f3f4f6;
}

.summary-bar {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.5rem 0;
}

.summary-label {
  font-size: 0.75rem;
  color: #6b7280;
}

.summary-income {
  font-size: 0.8rem;
  color: #1d4ed8;
  font-weight: 600;
}

.summary-expense {
  font-size: 0.8rem;
  color: #dc2626;
  font-weight: 600;
}

.summary-balance-group {
  display: flex;
  align-items: baseline;
  gap: 0.75rem;
}

.summary-balance-item {
  display: flex;
  align-items: baseline;
  gap: 0.25rem;
}

.summary-balance-label {
  font-size: 0.72rem;
  color: #9ca3af;
}

.summary-balance-value {
  font-size: 0.85rem;
  font-weight: 700;
  color: #374151;
  white-space: nowrap;
}

.list-card {
  background: #fff;
  border-radius: 12px;
  padding: 0.75rem 1rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

/* 本日セパレーター */
.today-divider {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.4rem 0;
  color: var(--theme-color);
}

.today-divider::before,
.today-divider::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--theme-color);
  opacity: 0.4;
}

.today-divider-label {
  font-size: 0.7rem;
  font-weight: 700;
  white-space: nowrap;
}

/* 口座変動ベース: モバイル用日付ヘッダー */
.sg-date-header {
  font-size: 0.75rem;
  font-weight: 700;
  color: #6b7280;
  padding: 0.5rem 0 0.2rem 0;
  border-top: 1px solid #e5e7eb;
}

.sg-date-header:first-child {
  border-top: none;
  padding-top: 0;
}

/* 口座変動ベース: ドラッグ対象ラッパー */
.sg-wrapper {
}

@media (min-width: 768px) {
  .transaction-list-view {
    gap: 1rem;
    min-height: calc(100dvh - 56px - 3rem);
    padding-bottom: 1.5rem;
  }

  .fab-add {
    bottom: 1.5rem;
  }

  .list-card {
    padding: 1rem 1.5rem;
  }

  .summary-label {
    font-size: 0.875rem;
  }

  .summary-income,
  .summary-expense {
    font-size: 0.95rem;
  }

  .toggle-btn {
    font-size: 0.9rem;
    padding: 0.6rem;
  }

  .filter-btn-label {
    display: inline;
  }

  /* PC版では日付ヘッダーを非表示 */
  .sg-date-header {
    display: none;
  }
}
</style>
