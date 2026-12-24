<template>
  <div
    class="row"
    :class="{ pending: status === 'pending', expandable: expandable, cancelled: isCancelled }"
    @click="expandable && $emit('toggle')"
  >
    <!-- PC版日付列（モバイルでは非表示） -->
    <div class="date-col">
      <span v-if="isFirstOfDate">{{ dayLabel }}</span>
    </div>

    <!-- ドラッグハンドル -->
    <div class="handle-col" @click.stop>⠿</div>

    <!-- 内容列: 1段目=項目名 / 2段目=タグ -->
    <div class="label-row">
      <span class="label">{{ label }}</span>
    </div>
    <div v-if="tags.length" class="tags-row">
      <span
        v-for="tag in tags"
        :key="tag.text"
        class="tag"
        :class="`tag-${tag.type}`"
      >{{ tag.text }}</span>
    </div>

    <!-- 金額列: 1段目=金額 / 2段目=残高（右端を金額と揃える） -->
    <div class="amount-row">
      <span class="amount" :class="effectiveType">
        {{ formatTransactionAmount(type, amount) }}
      </span>
    </div>
    <div v-if="balanceLabel" class="balance-row">
      <span class="balance">{{ balanceLabel }}</span>
    </div>

    <!-- アクション列: 1段目=編集 / 2段目=展開（常にレンダリングしてアライン統一） -->
    <div class="edit-row">
      <button v-if="canEdit" class="action-btn" title="編集" @click.stop="$emit('edit')"><Pencil :size="14" :stroke-width="1.75" /></button>
    </div>
    <div class="expand-row">
      <button
        v-if="expandable"
        class="action-btn expand-btn"
        :title="isExpanded ? '折りたたむ' : '展開する'"
        @click.stop="$emit('toggle')"
      >
        <ChevronDown v-if="isExpanded" :size="14" :stroke-width="1.75" />
        <ChevronUp v-else :size="14" :stroke-width="1.75" />
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { ChevronDown, ChevronUp, Pencil } from '@lucide/vue'
import { formatCurrency, formatTransactionAmount } from '@/utils/format'

export interface RowTag {
  text: string
  type: 'default' | 'method' | 'pending' | 'recurring' | 'cancelled' | 'unreconciled'
}

const props = withDefaults(
  defineProps<{
    date: string
    isFirstOfDate: boolean
    label: string
    tags: RowTag[]
    amount: number
    type: 'income' | 'expense'
    runningBalance: number
    balanceMode?: 'balance' | 'expense-total' | 'none'
    status?: string
    canEdit?: boolean
    isCancelled?: boolean
    expandable?: boolean
    isExpanded?: boolean
  }>(),
  {
    balanceMode: 'balance',
    status: 'confirmed',
    canEdit: false,
    isCancelled: false,
    expandable: false,
    isExpanded: false,
  },
)

defineEmits<{
  edit: []
  toggle: []
}>()

const dayLabel = computed(() => {
  const day = parseInt(props.date.split('-')[2] ?? '1', 10)
  return `${day}日`
})

// 返金（expense かつ amount < 0）などマイナスamountの場合にCSSクラスを反転
const effectiveType = computed(() => {
  const signed = props.type === 'income' ? props.amount : -props.amount
  return signed >= 0 ? 'income' : 'expense'
})

// 残高/支出累計の表示ラベル
const balanceLabel = computed(() => {
  if (props.balanceMode === 'none') return null
  if (props.balanceMode === 'expense-total') {
    return props.type === 'expense' ? `支出計 ${formatCurrency(props.runningBalance)}` : null
  }
  return `残${formatCurrency(props.runningBalance)}`
})
</script>

<style scoped>
/*
 * モバイル: ハンドル | 内容 | 金額 | アクション(固定幅)
 * 1行目=項目名/金額/編集ボタン、2行目=タグ/残高/展開ボタン。
 * 金額列・アクション列はそれぞれ同じグリッド列に2行を積むことで、
 * 金額と残高の右端が揃うようにする。
 */
.row {
  display: grid;
  grid-template-columns: 1.25rem 1fr auto 1.75rem;
  gap: 0 0.5rem;
  align-items: start;
  padding: 0.55rem 0 0.55rem 0.2rem;
  border-bottom: 1px solid #f3f4f6;
}

.row:last-child {
  border-bottom: none;
}

.row.pending {
  background: #fffbeb;
  border-radius: 6px;
}

.row.cancelled {
  opacity: 0.55;
}

.row.cancelled .label {
  text-decoration: line-through;
  color: #6b7280;
}

.row.cancelled .amount {
  text-decoration: line-through;
  color: #9ca3af !important;
}

.row.expandable {
  cursor: pointer;
}

.row.expandable:hover {
  background: #f9fafb;
  border-radius: 6px;
}

/* PC版日付列はモバイルでは非表示 */
.date-col {
  display: none;
}

/* ドラッグハンドル */
.handle-col {
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding-top: 0.15rem;
  color: #d1d5db;
  font-size: 1rem;
  line-height: 1;
  cursor: grab;
  user-select: none;
  flex-shrink: 0;
  touch-action: none;
  grid-column: 1;
  grid-row: 1;
}

.handle-col:active {
  cursor: grabbing;
}

.row:hover .handle-col {
  color: #9ca3af;
}

/* 内容列: 1段目=項目名 */
.label-row {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  grid-column: 2;
  grid-row: 1;
  min-width: 0;
}

.label {
  font-size: 0.875rem;
  color: #111827;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
  min-width: 0;
}

/* 内容列: 2段目=タグ */
.tags-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.2rem;
  grid-column: 2;
  grid-row: 2;
  margin-top: 0.2rem;
  min-width: 0;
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

.tag-method {
  background: #eff6ff;
  color: #1e40af;
}

.tag-pending {
  background: #fde68a;
  color: #92400e;
}

.tag-unreconciled {
  background: #ddd6fe;
  color: #5b21b6;
}

.tag-recurring {
  background: #d1fae5;
  color: #065f46;
}

.tag-cancelled {
  background: #f3f4f6;
  color: #6b7280;
  text-decoration: line-through;
}

/* 金額列: 1段目=金額 */
.amount-row {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-shrink: 0;
  grid-column: 3;
  grid-row: 1;
}

.amount {
  font-size: 0.95rem;
  font-weight: 700;
}

.amount.income {
  color: #1d4ed8;
}

.amount.expense {
  color: #dc2626;
}

/* 金額列: 2段目=残高（金額と右端を揃える） */
.balance-row {
  display: flex;
  justify-content: flex-end;
  flex-shrink: 0;
  grid-column: 3;
  grid-row: 2;
  margin-top: 0.2rem;
}

.balance {
  font-size: 0.72rem;
  color: #6b7280;
  white-space: nowrap;
  flex-shrink: 0;
}

/* アクション列（固定幅で全行のアライン統一）: 1段目=編集 */
.edit-row {
  display: flex;
  align-items: center;
  justify-content: center;
  grid-column: 4;
  grid-row: 1;
}

/* アクション列: 2段目=展開 */
.expand-row {
  display: flex;
  align-items: center;
  justify-content: center;
  grid-column: 4;
  grid-row: 2;
}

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


.expand-btn {
  color: #9ca3af;
}

/* PC版 */
@media (min-width: 768px) {
  /* PC版: 日付 | ハンドル | 内容 | 金額 | アクション(固定幅) */
  .row {
    grid-template-columns: 3rem 1.5rem 1fr auto 1.75rem;
    padding: 0.5rem 0 0.5rem 0;
  }

  .date-col {
    display: flex;
    align-items: flex-start;
    justify-content: flex-end;
    padding-top: 0.1rem;
    grid-column: 1;
    grid-row: 1;
  }

  .handle-col {
    grid-column: 2;
  }

  .label-row {
    grid-column: 3;
  }

  .tags-row {
    grid-column: 3;
  }

  .amount-row {
    grid-column: 4;
  }

  .balance-row {
    grid-column: 4;
  }

  .edit-row {
    grid-column: 5;
  }

  .expand-row {
    grid-column: 5;
  }

  .date-col span {
    font-size: 0.875rem;
    font-weight: 700;
    color: #6b7280;
  }

  .label {
    font-size: 0.95rem;
  }

  .amount {
    font-size: 1rem;
  }

  .balance {
    font-size: 0.9rem;
    font-weight: 600;
    color: #374151;
  }

  .tag {
    font-size: 0.7rem;
    padding: 0.1rem 0.45rem;
  }
}
</style>
