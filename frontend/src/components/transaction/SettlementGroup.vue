<template>
  <div
    class="settlement-group"
    :class="{ 'group-unreconciled': item.is_card_group && !item.reconciled }"
    :data-tx-id="item.is_card_group ? undefined : item.transaction_id"
    :data-card-tx-ids="item.is_card_group ? (item.items ?? []).map((d) => d.id).join(' ') : undefined"
  >
    <!-- カードグループ行 -->
    <template v-if="item.is_card_group">
      <TransactionRow
        :date="item.display_date"
        :is-first-of-date="isFirstOfDate"
        :label="item.label"
        :tags="cardGroupTags"
        :amount="item.amount"
        type="expense"
        :running-balance="item.running_balance ?? 0"
        :status="item.status"
        :expandable="true"
        :is-expanded="isExpanded"
        :can-edit="true"
        @toggle="toggleExpanded"
        @edit="startEditDate"
      />

      <!-- 引き落とし日インライン編集 -->
      <div v-if="isEditingDate" class="date-edit-bar">
        <label class="date-edit-label">引き落とし日</label>
        <input
          v-model="editDate"
          type="date"
          class="date-edit-input"
          :disabled="isUpdatingDate"
        />
        <div class="date-edit-actions">
          <button class="date-edit-btn confirm" :disabled="isUpdatingDate" @click="confirmEditDate">
            {{ isUpdatingDate ? '更新中…' : '変更' }}
          </button>
          <button class="date-edit-btn cancel" :disabled="isUpdatingDate" @click="cancelEditDate">
            キャンセル
          </button>
        </div>
      </div>

      <!-- 照合トグルバー（展開時のみ） -->
      <transition name="slide">
        <div v-if="isExpanded" class="reconcile-bar">
          <button
            class="reconcile-btn"
            :class="item.reconciled ? 'undo' : 'mark'"
            :disabled="isUpdatingReconciled || (!item.reconciled && hasPendingItems)"
            @click="toggleReconciled"
          >
            {{
              isUpdatingReconciled
                ? '更新中…'
                : item.reconciled
                  ? '未照合に戻す'
                  : '照合済にする'
            }}
          </button>
          <span v-if="!item.reconciled && hasPendingItems" class="reconcile-warning">
            未確定の項目があるため照合済みにできません
          </span>
        </div>
      </transition>

      <!-- 展開された明細 -->
      <transition name="slide">
        <ul v-if="isExpanded" class="detail-list">
          <li
            v-for="detail in item.items"
            :key="detail.id"
            :data-tx-id="detail.id"
            class="detail-item"
            :class="{ 'detail-pending': detail.status === 'pending', 'detail-cancelled': !!detail.cancelled_at }"
          >
            <span class="detail-date">{{ formatDetailDate(detail.transaction_date) }}</span>
            <div class="detail-info">
              <span class="detail-desc">{{ detail.description || '(メモなし)' }}</span>
              <div class="detail-tags">
                <span v-if="detail.cancelled_at" class="tag tag-cancelled">キャンセル</span>
                <template v-else>
                  <span v-if="detail.category" class="tag tag-default">{{ detail.category.name }}</span>
                  <span v-if="detail.status === 'pending'" class="tag tag-pending">未確定</span>
                </template>
              </div>
            </div>
            <div class="detail-right">
              <span class="detail-amount" :class="{ refund: detail.amount < 0, cancelled: !!detail.cancelled_at }">{{ formatTransactionAmount('expense', detail.amount) }}</span>
              <button
                class="action-btn"
                title="編集"
                @click.stop="$emit('edit-detail', detail)"
              >
                <Pencil :size="14" :stroke-width="1.75" />
              </button>
            </div>
          </li>
        </ul>
      </transition>
    </template>

    <!-- 個別取引行 -->
    <template v-else>
      <TransactionRow
        :date="item.display_date"
        :is-first-of-date="isFirstOfDate"
        :label="item.label"
        :tags="settlementTags"
        :amount="item.amount"
        :type="item.type"
        :running-balance="item.running_balance ?? 0"
        :status="item.status"
        :can-edit="!!item.transaction_id"
        :is-cancelled="!!item.cancelled_at"
        @edit="$emit('edit', item)"
      />
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { Pencil } from '@lucide/vue'
import { useAccountStore } from '@/stores/account'
import { updateSettlementPeriod } from '@/api/transactions'
import { formatTransactionAmount } from '@/utils/format'
import TransactionRow, { type RowTag } from './TransactionRow.vue'
import type { SettlementGroupItem, SettlementViewItemWithBalance } from '@/types'

const props = defineProps<{
  item: SettlementViewItemWithBalance
  isFirstOfDate: boolean
  defaultExpanded?: boolean
}>()

const emit = defineEmits<{
  edit: [item: SettlementViewItemWithBalance]
  'edit-detail': [item: SettlementGroupItem]
  'date-changed': []
}>()

const accountStore = useAccountStore()
const isExpanded = ref(!!props.defaultExpanded)
const isEditingDate = ref(false)
const editDate = ref('')
const isUpdatingDate = ref(false)
const isUpdatingReconciled = ref(false)

const cardGroupTags = computed<RowTag[]>(() => {
  const tags: RowTag[] = [{ text: 'カード引落', type: 'method' }]
  if (props.item.period_label) tags.push({ text: props.item.period_label, type: 'default' })
  if (props.item.status === 'pending') tags.push({ text: '未確定', type: 'pending' })
  if (!props.item.reconciled) tags.push({ text: '未照合', type: 'unreconciled' })
  return tags
})

const hasPendingItems = computed(() =>
  (props.item.items ?? []).some((detail) => detail.status === 'pending' && !detail.cancelled_at),
)

const settlementTags = computed<RowTag[]>(() => {
  const tags: RowTag[] = []
  if (props.item.cancelled_at) {
    tags.push({ text: 'キャンセル', type: 'cancelled' })
    return tags
  }
  if (props.item.status === 'pending') tags.push({ text: '未確定', type: 'pending' })
  if (props.item.is_recurring) tags.push({ text: '定期', type: 'recurring' })
  if (props.item.payment_method_name) tags.push({ text: props.item.payment_method_name, type: 'method' })
  return tags
})

function toggleExpanded(): void {
  isExpanded.value = !isExpanded.value
}

function startEditDate(): void {
  if (isEditingDate.value) {
    isEditingDate.value = false
    return
  }
  editDate.value = props.item.display_date
  isEditingDate.value = true
}

function cancelEditDate(): void {
  isEditingDate.value = false
}

async function confirmEditDate(): Promise<void> {
  if (!editDate.value || !props.item.settlement_period_id) return
  isUpdatingDate.value = true
  try {
    const accountId = accountStore.currentAccountId!
    await updateSettlementPeriod(accountId, props.item.settlement_period_id, {
      settlement_date: editDate.value,
    })
    isEditingDate.value = false
    emit('date-changed')
  } finally {
    isUpdatingDate.value = false
  }
}

async function toggleReconciled(): Promise<void> {
  if (!props.item.settlement_period_id) return
  isUpdatingReconciled.value = true
  try {
    const accountId = accountStore.currentAccountId!
    await updateSettlementPeriod(accountId, props.item.settlement_period_id, {
      reconciled: !props.item.reconciled,
    })
    emit('date-changed')
  } finally {
    isUpdatingReconciled.value = false
  }
}

function formatDetailDate(dateStr: string): string {
  const parts = dateStr.split('-')
  const month = parseInt(parts[1] ?? '1', 10)
  const day = parseInt(parts[2] ?? '1', 10)
  return `${month}/${day}`
}


</script>

<style scoped>
.settlement-group {
  border-bottom: 1px solid #f3f4f6;
}

.settlement-group:last-child {
  border-bottom: none;
}

/* 未照合カードグループはカード集計行のみ薄紫ハイライト（展開明細は元のままで、未確定の取引のみ黄色化） */
.settlement-group.group-unreconciled > :deep(.row) {
  background: #f5f3ff;
  border-radius: 6px;
}

/* 引き落とし日インライン編集バー */
.date-edit-bar {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.5rem 0.75rem;
  background: #eff6ff;
  border-left: 3px solid #1d4ed8;
  flex-wrap: wrap;
}

.date-edit-label {
  font-size: 0.75rem;
  font-weight: 600;
  color: #1e40af;
  flex-shrink: 0;
}

.date-edit-input {
  border: 1px solid #93c5fd;
  border-radius: 6px;
  padding: 0.3rem 0.5rem;
  font-size: 0.85rem;
  color: #1e3a8a;
  background: #fff;
}

.date-edit-actions {
  display: flex;
  gap: 0.5rem;
  flex-shrink: 0;
}

.date-edit-btn {
  border: none;
  border-radius: 6px;
  padding: 0.3rem 0.75rem;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
  flex-shrink: 0;
}

.date-edit-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.date-edit-btn.confirm {
  background: #1d4ed8;
  color: #fff;
}

.date-edit-btn.cancel {
  background: #e5e7eb;
  color: #374151;
}

/* 照合トグルバー */
.reconcile-bar {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.35rem 0.75rem;
  margin: 0 0 0.25rem;
  background: #fff;
}

.reconcile-warning {
  font-size: 0.7rem;
  color: #b45309;
}

.reconcile-btn {
  border: none;
  border-radius: 6px;
  padding: 0.25rem 0.7rem;
  font-size: 0.75rem;
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
}

.reconcile-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.reconcile-btn.mark {
  background: #7c3aed;
  color: #fff;
}

.reconcile-btn.undo {
  background: #e5e7eb;
  color: #374151;
}

/* 展開明細リスト */
.detail-list {
  list-style: none;
  margin: 0 0 0 1rem;
  padding: 0 0 0.5rem 1.1rem;
  border-left: 2px solid #e5e7eb;
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
}

.detail-item {
  display: grid;
  grid-template-columns: auto 1fr auto;
  gap: 0 0.4rem;
  align-items: start;
}

.detail-item.detail-pending {
  background: #fffbeb;
  border-radius: 4px;
}

.detail-item.detail-cancelled {
  opacity: 0.55;
}

.detail-item.detail-cancelled .detail-desc {
  text-decoration: line-through;
  color: #6b7280;
}

.detail-date {
  font-size: 0.65rem;
  color: #9ca3af;
  padding-top: 0.1rem;
  text-align: right;
  white-space: nowrap;
  min-width: 3em;
  font-variant-numeric: tabular-nums;
}

.detail-info {
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
  min-width: 0;
}

.detail-desc {
  font-size: 0.8rem;
  color: #374151;
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail-tags {
  display: flex;
  gap: 0.2rem;
}

.tag {
  font-size: 0.6rem;
  border-radius: 4px;
  padding: 0.1rem 0.35rem;
}

.tag-default {
  background: #f3f4f6;
  color: #6b7280;
}

.tag-pending {
  background: #fde68a;
  color: #92400e;
}

.tag-cancelled {
  background: #f3f4f6;
  color: #6b7280;
  text-decoration: line-through;
}

.detail-right {
  display: flex;
  align-items: center;
  gap: 0.2rem;
  flex-shrink: 0;
}

.detail-amount {
  font-size: 0.85rem;
  font-weight: 600;
  color: #dc2626;
  white-space: nowrap;
}

.detail-amount.cancelled {
  color: #9ca3af;
  text-decoration: line-through;
}

/* アクション（詳細行内で使用） */
.action-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: none;
  border: none;
  cursor: pointer;
  padding: 0.2rem;
  border-radius: 4px;
  opacity: 0.5;
  transition: opacity 0.2s, background 0.2s;
}

.action-btn:hover {
  opacity: 1;
  background: #f3f4f6;
}


/* スライドアニメーション */
.slide-enter-active,
.slide-leave-active {
  transition: max-height 0.25s ease, opacity 0.25s ease;
  max-height: 800px;
  overflow: hidden;
}

.slide-enter-from,
.slide-leave-to {
  max-height: 0;
  opacity: 0;
}

@media (min-width: 768px) {
  .detail-desc {
    font-size: 0.875rem;
  }

  .detail-amount {
    font-size: 0.9rem;
  }

  .detail-list {
    margin-left: 1.75rem;
    padding-left: 2rem;
  }
}
</style>
