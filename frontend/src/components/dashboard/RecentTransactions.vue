<template>
  <div class="recent-transactions">
    <div class="section-header">
      <h3 class="section-title">最近の取引</h3>
      <router-link to="/transactions" class="view-all">すべて見る</router-link>
    </div>

    <EmptyState v-if="transactions.length === 0" :icon="ClipboardList" message="取引がありません" />

    <ul v-else class="transaction-list">
      <li
        v-for="tx in transactions"
        :key="tx.id"
        class="transaction-item clickable"
        :class="tx.type"
        @click="$emit('edit', tx)"
      >
        <div class="tx-info">
          <span class="tx-date">{{ formatDate(tx.transaction_date) }}</span>
          <span class="tx-desc">{{ tx.description || '(メモなし)' }}</span>
          <span v-if="tx.category" class="tx-category">{{ tx.category.name }}</span>
        </div>
        <div class="tx-right">
          <span class="tx-amount" :class="tx.type">
            {{ tx.type === 'income' ? '+' : '-' }}{{ formatCurrency(tx.amount) }}
          </span>
          <span v-if="tx.payment_method" class="tx-method">
            {{ tx.payment_method.name }}
          </span>
        </div>
      </li>
    </ul>

    <!-- pending 取引 -->
    <template v-if="pendingTransactions.length > 0">
      <div class="section-header pending-header">
        <h3 class="section-title warning">未確認の取引 ({{ pendingTransactions.length }}件)</h3>
      </div>
      <ul class="transaction-list pending-list">
        <li
          v-for="tx in pendingTransactions"
          :key="tx.id"
          class="transaction-item pending clickable"
          @click="$emit('edit', tx)"
        >
          <div class="tx-info">
            <span class="tx-date">{{ formatDate(tx.transaction_date) }}</span>
            <span class="tx-desc">{{ tx.description || '(メモなし)' }}</span>
            <span v-if="tx.category" class="tx-category">{{ tx.category.name }}</span>
          </div>
          <div class="tx-right">
            <span class="tx-amount" :class="tx.type">
              {{ tx.type === 'income' ? '+' : '-' }}{{ formatCurrency(tx.amount) }}
            </span>
            <span v-if="tx.payment_method" class="tx-method">
              {{ tx.payment_method.name }}
            </span>
            <span class="pending-badge">未確定</span>
          </div>
        </li>
      </ul>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ClipboardList } from '@lucide/vue'
import { formatCurrency, formatDate } from '@/utils/format'
import EmptyState from '@/components/common/EmptyState.vue'
import type { TransactionResponse } from '@/types'

defineProps<{
  transactions: TransactionResponse[]
  pendingTransactions: TransactionResponse[]
}>()

defineEmits<{
  edit: [transaction: TransactionResponse]
}>()
</script>

<style scoped>
.recent-transactions {
  background: #fff;
  border-radius: 12px;
  padding: 1.25rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.75rem;
}

.pending-header {
  margin-top: 1rem;
}

.section-title {
  font-size: 0.9rem;
  font-weight: 600;
  color: #374151;
  margin: 0;
}

.section-title.warning {
  color: #d97706;
}

.view-all {
  font-size: 0.8rem;
  color: var(--theme-color);
  text-decoration: none;
}

.view-all:hover {
  text-decoration: underline;
}

.transaction-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.pending-list {
  border: 1px solid #fde68a;
  border-radius: 8px;
  padding: 0.5rem;
  background: #fffbeb;
}

.transaction-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.5rem 0;
  border-bottom: 1px solid #f3f4f6;
  gap: 0.5rem;
}

.transaction-item:last-child {
  border-bottom: none;
}

.transaction-item.clickable {
  cursor: pointer;
  border-radius: 6px;
  padding-left: 0.25rem;
  padding-right: 0.25rem;
  transition: background 0.1s;
}

.transaction-item.clickable:hover {
  background: #f9fafb;
}

.tx-info {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  flex: 1;
  min-width: 0;
}

.tx-date {
  font-size: 0.7rem;
  color: #9ca3af;
}

.tx-desc {
  font-size: 0.875rem;
  color: #111827;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.tx-category {
  font-size: 0.7rem;
  color: #6b7280;
  background: #f3f4f6;
  border-radius: 4px;
  padding: 0.1rem 0.4rem;
  display: inline-block;
  width: fit-content;
}

.tx-right {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 0.15rem;
  flex-shrink: 0;
}

.tx-amount {
  font-size: 0.95rem;
  font-weight: 600;
}

.tx-amount.income {
  color: #1d4ed8;
}

.tx-amount.expense {
  color: #dc2626;
}

.tx-method {
  font-size: 0.7rem;
  color: #9ca3af;
}

.pending-badge {
  font-size: 0.65rem;
  background: #fde68a;
  color: #92400e;
  border-radius: 4px;
  padding: 0.1rem 0.4rem;
}
</style>
