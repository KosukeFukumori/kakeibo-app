<template>
  <div class="recent-view">
    <EmptyState v-if="!loading && transactions.length === 0" :icon="ClipboardList" message="取引がありません" />
    <div v-else class="list-card">
      <ul class="recent-list">
        <li
          v-for="t in transactions"
          :key="t.id"
          class="recent-item"
          :class="{ deleted: t.deleted_at }"
          @click="openEdit(t)"
        >
          <div class="recent-row recent-row-top">
            <span class="recent-date">{{ formatDateLong(t.transaction_date) }}</span>
            <span class="recent-desc">{{ t.description || '(メモなし)' }}</span>
            <span v-if="t.deleted_at" class="deleted-badge">削除済み</span>
          </div>
          <div class="recent-row recent-row-bottom">
            <span class="recent-updated" :title="formatDateTime(t.updated_at)">
              変更日時: {{ formatRelativeTime(t.updated_at) }}（{{ formatDateTime(t.updated_at) }}）
            </span>
            <span class="recent-amount" :class="(t.type === 'income') !== (t.amount < 0) ? 'income' : 'expense'">
              {{ formatTransactionAmount(t.type, t.amount) }}
            </span>
          </div>
        </li>
      </ul>

      <!-- 無限スクロール sentinel -->
      <div ref="sentinelRef" class="sentinel">
        <LoadingSpinner v-if="loadingMore" />
      </div>
    </div>

    <TransactionForm
      v-if="editTarget"
      :transaction="editTarget"
      @close="editTarget = null"
      @saved="onSaved"
      @deleted="onSaved"
      @restored="onSaved"
    />
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { ClipboardList } from '@lucide/vue'
import TransactionForm from '@/components/transaction/TransactionForm.vue'
import LoadingSpinner from '@/components/common/LoadingSpinner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import { listRecentTransactions } from '@/api/transactions'
import { formatDateLong, formatTransactionAmount } from '@/utils/format'
import { useAccountStore } from '@/stores/account'
import { useTransactionStore } from '@/stores/transactions'
import type { TransactionResponse } from '@/types'

const PAGE_SIZE = 20

const accountStore = useAccountStore()
const transactionStore = useTransactionStore()

const transactions = ref<TransactionResponse[]>([])
const loading = ref(false)
const loadingMore = ref(false)
const hasMore = ref(true)
const editTarget = ref<TransactionResponse | null>(null)
const sentinelRef = ref<HTMLElement | null>(null)
let observer: IntersectionObserver | null = null

async function fetchInitial(): Promise<void> {
  loading.value = true
  hasMore.value = true
  try {
    const result = await listRecentTransactions(accountStore.currentAccountId!, PAGE_SIZE, true, 0)
    transactions.value = result
    if (result.length < PAGE_SIZE) hasMore.value = false
  } finally {
    loading.value = false
  }
}

async function fetchMore(): Promise<void> {
  if (loadingMore.value || !hasMore.value) return
  loadingMore.value = true
  try {
    const result = await listRecentTransactions(
      accountStore.currentAccountId!,
      PAGE_SIZE,
      true,
      transactions.value.length,
    )
    transactions.value.push(...result)
    if (result.length < PAGE_SIZE) hasMore.value = false
  } finally {
    loadingMore.value = false
  }
}

function openEdit(t: TransactionResponse): void {
  editTarget.value = t
}

async function onSaved(): Promise<void> {
  editTarget.value = null
  await fetchInitial()
}

// 「元に戻す」など画面外で取引が変わったら再取得する
watch(() => transactionStore.changeRevision, fetchInitial)

function setupObserver(): void {
  observer = new IntersectionObserver(
    (entries) => {
      if (entries[0]?.isIntersecting) fetchMore()
    },
    { rootMargin: '100px' },
  )
  if (sentinelRef.value) observer.observe(sentinelRef.value)
}

/** ISO日時文字列をJSTの「YYYY/M/D HH:MM」形式で返す */
function formatDateTime(isoStr: string): string {
  const d = toJST(isoStr)
  const m = d.getMonth() + 1
  const day = d.getDate()
  const h = String(d.getHours()).padStart(2, '0')
  const min = String(d.getMinutes()).padStart(2, '0')
  return `${d.getFullYear()}/${m}/${day} ${h}:${min}`
}

function formatRelativeTime(isoStr: string): string {
  const now = new Date()
  const target = toJST(isoStr)
  const diffMs = now.getTime() - target.getTime()
  const diffSec = Math.floor(diffMs / 1000)

  if (diffSec < 60) return 'たった今'
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}分前`
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}時間前`
  if (diffSec < 86400 * 2) return '昨日'
  if (diffSec < 86400 * 7) return `${Math.floor(diffSec / 86400)}日前`

  const y = target.getFullYear()
  const m = target.getMonth() + 1
  const d = target.getDate()
  return `${y}/${m}/${d}`
}

function toJST(isoStr: string): Date {
  const d = new Date(isoStr)
  if (!isoStr.includes('Z') && !isoStr.includes('+') && !isoStr.match(/-\d{2}:\d{2}$/)) {
    return new Date(d.getTime() + 9 * 60 * 60 * 1000)
  }
  return d
}

onMounted(async () => {
  await fetchInitial()
  setupObserver()
})

onUnmounted(() => {
  observer?.disconnect()
})
</script>

<style scoped>
.recent-view {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.list-card {
  background: #fff;
  border-radius: 12px;
  padding: 0.75rem 1rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.recent-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.recent-item {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  padding: 0.625rem 0;
  border-bottom: 1px solid #f3f4f6;
  cursor: pointer;
  transition: background 0.15s;
  border-radius: 6px;
}

.recent-item:last-child {
  border-bottom: none;
}

.recent-item:hover {
  background: #f9fafb;
}

.recent-row {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  min-width: 0;
}

.recent-row-top {
  justify-content: flex-start;
}

.recent-row-bottom {
  justify-content: space-between;
}

.recent-date {
  font-size: 0.75rem;
  color: #6b7280;
  white-space: nowrap;
  flex-shrink: 0;
}

.recent-desc {
  font-size: 0.875rem;
  color: #111827;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}

.recent-amount {
  font-size: 0.875rem;
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
}

.recent-amount.income {
  color: #1d4ed8;
}

.recent-amount.expense {
  color: #dc2626;
}

.recent-updated {
  font-size: 0.7rem;
  color: #9ca3af;
  white-space: nowrap;
}

.recent-item.deleted {
  cursor: pointer;
  opacity: 0.6;
  background: #fef2f2;
  border-radius: 6px;
}

.recent-item.deleted:hover {
  background: #fee2e2;
}

.deleted-badge {
  font-size: 0.65rem;
  font-weight: 600;
  color: #b91c1c;
  background: #fee2e2;
  border-radius: 4px;
  padding: 1px 5px;
  flex-shrink: 0;
}

.sentinel {
  display: flex;
  justify-content: center;
  padding: 0.5rem 0;
  min-height: 1px;
}

@media (min-width: 768px) {
  .recent-view {
    gap: 1rem;
  }

  .list-card {
    padding: 1rem 1.5rem;
  }

  .recent-item {
    padding: 0.75rem 0;
  }
}
</style>
