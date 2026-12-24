<template>
  <div class="monthly-summary">
    <div class="summary-header">
      <h3 class="section-title">今月の収支</h3>
      <div class="summary-links">
        <RouterLink to="/transactions" class="list-link">今月の取引一覧</RouterLink>
        <RouterLink :to="`/reports?month=${summary.month}`" class="list-link secondary">
          詳しい分析
        </RouterLink>
      </div>
    </div>
    <div class="summary-grid">
      <div class="summary-item income">
        <span class="label">収入</span>
        <span class="amount">{{ formatCurrency(summary.income_total) }}</span>
      </div>
      <div class="summary-item expense">
        <span class="label">支出</span>
        <span class="amount">{{ formatCurrency(summary.expense_total) }}</span>
      </div>
      <div class="summary-item balance" :class="summary.balance >= 0 ? 'surplus' : 'deficit'">
        <span class="label">差額</span>
        <span class="amount">
          {{ summary.balance >= 0 ? '+' : '' }}{{ formatCurrency(summary.balance) }}
        </span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { formatCurrency } from '@/utils/format'
import type { MonthlySummaryResponse } from '@/types'

defineProps<{
  summary: MonthlySummaryResponse
}>()
</script>

<style scoped>
.monthly-summary {
  background: #fff;
  border-radius: 12px;
  padding: 1.25rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.summary-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.75rem;
}

.summary-links {
  display: flex;
  gap: 0.5rem;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.section-title {
  font-size: 0.9rem;
  font-weight: 600;
  color: #374151;
  margin: 0;
}

.list-link {
  font-size: 0.72rem;
  font-weight: 600;
  color: var(--theme-color);
  text-decoration: none;
  border: 1.5px solid var(--theme-color);
  border-radius: 20px;
  padding: 0.2rem 0.65rem;
  white-space: nowrap;
  transition: background 0.15s, color 0.15s;
}

.list-link:hover {
  background: var(--theme-color);
  color: #fff;
}

.list-link.secondary {
  border-color: #cbd5e1;
  color: #475569;
}

.list-link.secondary:hover {
  background: #475569;
  border-color: #475569;
}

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
  border-radius: 8px;
}

.label {
  font-size: 0.7rem;
  color: #6b7280;
}

.amount {
  font-size: 1rem;
  font-weight: 700;
}

.income {
  background: #eff6ff;
}

.income .amount {
  color: #1d4ed8;
}

.expense {
  background: #fef2f2;
}

.expense .amount {
  color: #dc2626;
}

.balance {
  background: #f0f9ff;
}

.surplus .amount {
  color: #0284c7;
}

.deficit .amount {
  color: #dc2626;
}

@media (max-width: 640px) {
  .summary-grid {
    grid-template-columns: 1fr 1fr;
  }

  .summary-item.balance {
    grid-column: 1 / -1;
  }
}
</style>
