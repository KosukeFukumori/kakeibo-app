<template>
  <div v-if="items.length > 0" class="annual-usage-card">
    <h3 class="section-title">カード年間利用額</h3>
    <ul class="usage-list">
      <li v-for="item in items" :key="item.payment_method_id" class="usage-item">
        <div class="usage-header">
          <span class="card-name">{{ item.payment_method_name }}</span>
          <span class="period">{{ formatPeriod(item.period_start, item.period_end) }}</span>
        </div>
        <div class="usage-amount">{{ formatCurrency(item.total_amount) }}</div>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { formatCurrency } from '@/utils/format'
import type { AnnualUsageItem } from '@/types'

defineProps<{
  items: AnnualUsageItem[]
}>()

function formatPeriod(start: string, end: string): string {
  const s = new Date(start)
  const e = new Date(end)
  const fmt = (d: Date) => `${d.getFullYear()}/${d.getMonth() + 1}/${d.getDate()}`
  return `${fmt(s)} 〜 ${fmt(e)}`
}
</script>

<style scoped>
.annual-usage-card {
  background: #fff;
  border-radius: 12px;
  padding: 1.25rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.section-title {
  font-size: 0.9rem;
  font-weight: 600;
  color: #374151;
  margin: 0 0 0.75rem;
}

.usage-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.usage-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.625rem 0.75rem;
  background: #f9fafb;
  border-radius: 8px;
}

.usage-header {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.15rem;
  flex: 1;
  min-width: 0;
}

.card-name {
  font-size: 0.875rem;
  font-weight: 600;
  color: #374151;
  white-space: nowrap;
}

.period {
  font-size: 0.7rem;
  color: #9ca3af;
  white-space: nowrap;
}

.usage-amount {
  font-size: 1rem;
  font-weight: 700;
  color: #dc2626;
  white-space: nowrap;
  margin-left: 0.75rem;
}
</style>
