<template>
  <div class="filter-panel">
    <slot name="before" />
    <select :value="modelValue.category" class="filter-select" @change="onUpdate('category', ($event.target as HTMLSelectElement).value)">
      <option value="">カテゴリ: すべて</option>
      <option v-for="cat in categories" :key="cat.id" :value="cat.id">{{ cat.name }}</option>
    </select>
    <select :value="modelValue.paymentMethod" class="filter-select" @change="onUpdate('paymentMethod', ($event.target as HTMLSelectElement).value)">
      <option value="">支払い方法: すべて</option>
      <option v-for="method in paymentMethods" :key="method.id" :value="method.id">{{ method.name }}</option>
    </select>
    <select :value="modelValue.status" class="filter-select" @change="onUpdate('status', ($event.target as HTMLSelectElement).value)">
      <option value="">ステータス: すべて</option>
      <option value="pending">未確定のみ</option>
    </select>
    <slot name="after" />
    <button
      v-if="hasActiveFilter"
      class="filter-clear-btn"
      @click="onClear"
    ><X :size="14" :stroke-width="1.75" /> クリア</button>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { X } from '@lucide/vue'

import type { CategoryResponse, PaymentMethodResponse } from '@/types'

export interface FilterValues {
  category: string
  paymentMethod: string
  status: string
}

const props = defineProps<{
  categories: CategoryResponse[]
  paymentMethods: PaymentMethodResponse[]
  modelValue: FilterValues
}>()

const emit = defineEmits<{
  'update:modelValue': [value: FilterValues]
  change: []
}>()

const hasActiveFilter = computed(() =>
  props.modelValue.category !== '' ||
  props.modelValue.paymentMethod !== '' ||
  props.modelValue.status !== '',
)

function onUpdate(key: keyof FilterValues, value: string): void {
  emit('update:modelValue', { ...props.modelValue, [key]: value })
  emit('change')
}

function onClear(): void {
  emit('update:modelValue', { category: '', paymentMethod: '', status: '' })
  emit('change')
}
</script>

<style scoped>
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

.filter-select:focus {
  border-color: var(--theme-color);
}

.filter-clear-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.25rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 0.5rem 0.75rem;
  font-size: 0.8rem;
  background: #fff;
  color: #6b7280;
  cursor: pointer;
  white-space: nowrap;
  transition: background 0.15s, color 0.15s;
}

.filter-clear-btn:hover {
  background: #f3f4f6;
  color: #374151;
}

@media (min-width: 600px) {
  .filter-panel {
    flex-direction: row;
    flex-wrap: wrap;
  }
  .filter-select {
    flex: 1 1 calc(33.33% - 0.35rem);
    min-width: 0;
  }
  .filter-clear-btn {
    flex: 1 1 calc(33.33% - 0.35rem);
  }
}
</style>
