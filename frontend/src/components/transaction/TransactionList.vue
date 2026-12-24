<template>
  <div class="transaction-list-wrap">
    <EmptyState v-if="props.transactions.length === 0" :icon="ClipboardList" message="取引がありません" />

    <div v-else class="list">
      <template v-for="item in displayGroups" :key="item.kind === 'divider' ? 'today-divider' : item.group.date">
        <!-- 本日セパレーター -->
        <div v-if="item.kind === 'divider'" class="today-divider">
          <span class="today-divider-label">本日</span>
        </div>

        <!-- 通常グループ -->
        <template v-else>
          <!-- モバイル用日付ヘッダー（PC では非表示） -->
          <div class="date-header">{{ formatDay(item.group.date) }}</div>

          <draggable
            v-model="item.group.items"
            item-key="id"
            handle=".handle-col"
            :animation="150"
            :delay="200"
            :delay-on-touch-only="true"
            @end="onSortEnd(item.group)"
          >
            <template #item="{ element: tx, index: idx }">
              <div class="row-wrapper" :data-tx-id="tx.id">
                <TransactionRow
                  :date="tx.transaction_date"
                  :is-first-of-date="idx === 0"
                  :label="tx.description || '(メモなし)'"
                  :tags="buildTags(tx)"
                  :amount="tx.amount"
                  :type="tx.type"
                  :running-balance="tx.running_balance"
                  balance-mode="none"
                  :status="tx.status"
                  :can-edit="true"
                  :is-cancelled="!!tx.cancelled_at"
                  @edit="$emit('edit', tx)"
                />
              </div>
            </template>
          </draggable>
        </template>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ClipboardList } from '@lucide/vue'
import draggable from 'vuedraggable'
import { useAccountStore } from '@/stores/account'
import { reorderTransactions } from '@/api/transactions'
import TransactionRow, { type RowTag } from './TransactionRow.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import type { TransactionWithBalance } from '@/types'

const props = defineProps<{
  transactions: TransactionWithBalance[]
}>()

const emit = defineEmits<{
  edit: [transaction: TransactionWithBalance]
  reordered: []
}>()

const accountStore = useAccountStore()

type Group = { date: string; items: TransactionWithBalance[] }

function buildGroups(txs: TransactionWithBalance[]): Group[] {
  const groups: Group[] = []
  for (const tx of txs) {
    const last = groups[groups.length - 1]
    if (!last || last.date !== tx.transaction_date) {
      groups.push({ date: tx.transaction_date, items: [tx] })
    } else {
      last.items.push(tx)
    }
  }
  return groups
}

const localGroups = ref<Group[]>(buildGroups(props.transactions))

watch(
  () => props.transactions,
  (newVal) => {
    localGroups.value = buildGroups(newVal)
},
)

type DisplayGroup =
  | { kind: 'group'; group: Group }
  | { kind: 'divider' }

const displayGroups = computed<DisplayGroup[]>(() => {
  const now = new Date()
  const todayStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`

  const hasFuture = localGroups.value.some((g) => g.date > todayStr)
  const hasPast = localGroups.value.some((g) => g.date <= todayStr)

  if (!hasFuture || !hasPast) {
    return localGroups.value.map((g) => ({ kind: 'group' as const, group: g }))
  }

  const result: DisplayGroup[] = []
  let dividerInserted = false
  for (const group of localGroups.value) {
    if (!dividerInserted && group.date <= todayStr) {
      result.push({ kind: 'divider' })
      dividerInserted = true
    }
    result.push({ kind: 'group', group })
  }
  return result
})

function buildTags(tx: TransactionWithBalance): RowTag[] {
  const tags: RowTag[] = []
  if (tx.cancelled_at) {
    tags.push({ text: 'キャンセル', type: 'cancelled' })
    return tags
  }
  if (tx.category) tags.push({ text: tx.category.name, type: 'default' })
  if (tx.payment_method) tags.push({ text: tx.payment_method.name, type: 'method' })
  if (tx.status === 'pending') tags.push({ text: '未確定', type: 'pending' })
  if (tx.is_recurring) tags.push({ text: '定期', type: 'recurring' })
  return tags
}

function formatDay(dateStr: string): string {
  const day = parseInt(dateStr.split('-')[2] ?? '1', 10)
  return `${day}日`
}

async function onSortEnd(group: Group): Promise<void> {
  try {
    await reorderTransactions(accountStore.currentAccountId!, {
      ordered_ids: group.items.map((tx) => tx.id),
    })
    emit('reordered')
  } catch {
    localGroups.value = buildGroups(props.transactions)
  }
}
</script>

<style scoped>
.transaction-list-wrap {
  width: 100%;
}

.list {
  display: flex;
  flex-direction: column;
}

/* モバイル用日付ヘッダー（PC では非表示） */
.date-header {
  font-size: 0.75rem;
  font-weight: 700;
  color: #6b7280;
  padding: 0.5rem 0 0.2rem 0;
  border-top: 1px solid #e5e7eb;
}

.date-header:first-child {
  border-top: none;
  padding-top: 0;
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

/* 行ラッパー */
.row-wrapper {
}

@media (min-width: 768px) {
  .date-header {
    display: none;
  }
}
</style>
