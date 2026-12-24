<template>
  <div class="monthly-generate-view">
    <h2 class="page-title">月次登録</h2>

    <!-- 月選択 -->
    <div class="month-selector">
      <input v-model="selectedMonth" type="month" class="month-input" />
      <span v-if="isLoading" class="loading-text">取得中...</span>
    </div>

    <!-- エラー表示 -->
    <p v-if="errorMsg" class="error-msg">{{ errorMsg }}</p>

    <!-- プレビューリスト -->
    <div v-if="preview" class="preview-section">
      <div class="preview-header">
        <span class="preview-count">{{ preview.items.length }} 件</span>
        <div class="bulk-actions">
          <button class="btn-check-all" @click="checkAll(true)">全選択</button>
          <button class="btn-check-all" @click="checkAll(false)">全解除</button>
        </div>
      </div>

      <EmptyState
        v-if="preview.items.length === 0"
        :icon="Repeat"
        message="この月に登録できる月次取引はありません"
        hint="設定の「月次取引」で、毎月決まった取引を登録するとここに表示されます。"
      >
        <router-link to="/settings?tab=recurring" class="empty-action-btn secondary">月次取引を設定する</router-link>
      </EmptyState>

      <ul class="preview-list">
        <li
          v-for="(item, idx) in preview.items"
          :key="item.recurring_id"
          :class="['preview-item', { disabled: item.already_exists }]"
        >
          <label class="item-check">
            <input
              v-model="checked[idx]"
              type="checkbox"
              :disabled="item.already_exists"
            />
          </label>
          <div class="item-body">
            <div class="item-row1">
              <span :class="['type-badge', item.type]">
                {{ item.type === 'income' ? '収入' : '支出' }}
              </span>
              <span class="item-date">{{ item.transaction_date }}</span>
              <span class="item-desc">{{ item.description }}</span>
              <span v-if="item.already_exists" class="registered-badge">登録済み</span>
            </div>
            <div class="item-row2">
              <span v-if="item.category" class="item-meta">{{ item.category.name }}</span>
              <span v-if="item.payment_method" class="item-meta">{{ item.payment_method.name }}</span>
            </div>
            <div class="item-amount-row">
              <template v-if="item.amount > 0">
                <span class="item-amount">¥{{ item.amount.toLocaleString() }}</span>
              </template>
              <template v-else>
                <span class="amount-label">金額:</span>
                <div class="amount-input-wrap">
                  <span class="currency">¥</span>
                  <input
                    v-model.number="amounts[idx]"
                    type="number"
                    class="amount-input"
                    min="1"
                    inputmode="numeric"
                    placeholder="入力必須"
                    :disabled="item.already_exists || !checked[idx]"
                  />
                </div>
              </template>
              <label v-if="checked[idx] && !item.already_exists" class="pending-check">
                <input v-model="pendingFlags[idx]" type="checkbox" />
                未確定
              </label>
            </div>
          </div>
        </li>
      </ul>

      <div class="submit-area">
        <p class="submit-summary">
          登録対象: {{ confirmableCount }} 件
          <span v-if="pendingAmountCount > 0" class="warn">
            （金額未入力: {{ pendingAmountCount }} 件）
          </span>
        </p>
        <button
          class="btn-confirm"
          :disabled="confirmableCount === 0 || pendingAmountCount > 0 || isConfirming"
          @click="handleConfirm"
        >
          {{ isConfirming ? '登録中...' : '一括登録' }}
        </button>
      </div>

      <p v-if="successMsg" class="success-msg">{{ successMsg }}</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Repeat } from '@lucide/vue'
import { previewMonthlyGenerate, confirmMonthlyGenerate } from '@/api/monthlyGenerate'
import { useAccountStore } from '@/stores/account'
import type { MonthlyGeneratePreviewResponse } from '@/types'
import EmptyState from '@/components/common/EmptyState.vue'

const accountStore = useAccountStore()
const router = useRouter()

// デフォルト: 当月
const today = new Date()
const selectedMonth = ref(
  `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}`,
)

const isLoading = ref(false)
const isConfirming = ref(false)
const errorMsg = ref('')
const successMsg = ref('')
const preview = ref<MonthlyGeneratePreviewResponse | null>(null)
const checked = ref<boolean[]>([])
const amounts = ref<number[]>([])
const pendingFlags = ref<boolean[]>([])

watch(selectedMonth, () => { loadPreview() }, { immediate: true })

async function loadPreview(): Promise<void> {
  isLoading.value = true
  errorMsg.value = ''
  successMsg.value = ''
  try {
    preview.value = await previewMonthlyGenerate(accountStore.currentAccountId!, selectedMonth.value)
    // 既登録はデフォルト unchecked、それ以外は checked
    checked.value = preview.value.items.map((item) => !item.already_exists)
    amounts.value = preview.value.items.map((item) => item.amount)
    pendingFlags.value = preview.value.items.map((item) => item.default_pending)
  } catch {
    errorMsg.value = 'プレビューの取得に失敗しました'
  } finally {
    isLoading.value = false
  }
}

function checkAll(value: boolean): void {
  if (!preview.value) return
  checked.value = preview.value.items.map((item) => (item.already_exists ? false : value))
}

function getEffectiveAmount(item: { amount: number }, idx: number): number {
  return item.amount > 0 ? item.amount : (amounts.value[idx] ?? 0)
}

// checked かつ amount > 0 のアイテム数
const confirmableCount = computed(() => {
  if (!preview.value) return 0
  return preview.value.items.filter((item, idx) => {
    if (!checked.value[idx]) return false
    return getEffectiveAmount(item, idx) > 0
  }).length
})

// checked だが amount が未入力（0以下）のアイテム数
const pendingAmountCount = computed(() => {
  if (!preview.value) return 0
  return preview.value.items.filter((item, idx) => {
    if (!checked.value[idx]) return false
    return getEffectiveAmount(item, idx) <= 0
  }).length
})

async function handleConfirm(): Promise<void> {
  if (!preview.value) return
  isConfirming.value = true
  errorMsg.value = ''
  successMsg.value = ''
  try {
    const confirmItems = preview.value.items
      .filter((item, idx) => checked.value[idx] && !item.already_exists)
      .map((item) => {
        const i = preview.value!.items.indexOf(item)
        return {
          recurring_id: item.recurring_id,
          transaction_date: item.transaction_date,
          type: item.type,
          description: item.description,
          amount: getEffectiveAmount(item, i),
          category_id: item.category_id,
          payment_method_id: item.payment_method_id,
          status: (pendingFlags.value[i] ? 'pending' : 'confirmed') as 'confirmed' | 'pending',
        }
      })

    // 月次登録リマインダーは登録済みの取引からサーバー側で判定するので、ここで非表示設定は書かない
    await confirmMonthlyGenerate(accountStore.currentAccountId!, { items: confirmItems })
    await router.push({ name: 'TransactionList' })
  } catch {
    errorMsg.value = '登録に失敗しました'
  } finally {
    isConfirming.value = false
  }
}
</script>

<style scoped>
.monthly-generate-view {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.page-title {
  font-size: 1.25rem;
  font-weight: 800;
  color: #111827;
  margin: 0;
}

.month-selector {
  display: flex;
  gap: 0.75rem;
  align-items: center;
  background: #fff;
  border-radius: 12px;
  padding: 1rem 1.25rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.month-input {
  border: 1px solid #d1d5db;
  border-radius: 8px;
  padding: 0.5rem 0.75rem;
  font-size: 1rem;
  flex: 1;
}

.loading-text {
  font-size: 0.9rem;
  color: #6b7280;
  white-space: nowrap;
  flex-shrink: 0;
}

.btn-preview:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.error-msg {
  background: #fef2f2;
  color: #dc2626;
  border-radius: 8px;
  padding: 0.75rem 1rem;
  font-size: 0.875rem;
  margin: 0;
}

.success-msg {
  background: #ecfdf5;
  color: #059669;
  border-radius: 8px;
  padding: 0.75rem 1rem;
  font-size: 0.875rem;
  margin: 0;
}

.preview-section {
  background: #fff;
  border-radius: 12px;
  padding: 1.25rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.preview-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.75rem;
}

.preview-count {
  font-size: 0.875rem;
  color: #6b7280;
}

.bulk-actions {
  display: flex;
  gap: 0.5rem;
}

.btn-check-all {
  background: none;
  border: 1px solid #d1d5db;
  border-radius: 5px;
  padding: 0.25rem 0.6rem;
  font-size: 0.75rem;
  color: #374151;
  cursor: pointer;
}

.btn-check-all:hover {
  background: #f3f4f6;
}

.preview-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0;
}

.preview-item {
  display: flex;
  gap: 0.75rem;
  align-items: flex-start;
  padding: 0.75rem 0;
  border-bottom: 1px solid #f3f4f6;
}

.preview-item:last-child {
  border-bottom: none;
}

.preview-item.disabled {
  opacity: 0.55;
}

.item-check {
  padding-top: 0.2rem;
  flex-shrink: 0;
}

.item-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
}

.item-row1 {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.4rem;
}

.type-badge {
  font-size: 0.7rem;
  padding: 0.15rem 0.4rem;
  border-radius: 4px;
  font-weight: 600;
  flex-shrink: 0;
}

.type-badge.income {
  background: #dbeafe;
  color: #1e40af;
}

.type-badge.expense {
  background: #fee2e2;
  color: #991b1b;
}

.item-date {
  font-size: 0.8rem;
  color: #6b7280;
  flex-shrink: 0;
}

.item-desc {
  font-size: 0.875rem;
  color: #111827;
  font-weight: 600;
}

.registered-badge {
  font-size: 0.7rem;
  padding: 0.1rem 0.4rem;
  border-radius: 4px;
  background: #fef3c7;
  color: #92400e;
  font-weight: 600;
}

.item-row2 {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
}

.item-meta {
  font-size: 0.75rem;
  color: #6b7280;
}

.item-amount-row {
  display: flex;
  align-items: center;
  gap: 0.4rem;
}

.item-amount {
  font-size: 0.9rem;
  font-weight: 700;
  color: #374151;
}

.amount-label {
  font-size: 0.8rem;
  color: #6b7280;
}

.amount-input-wrap {
  position: relative;
  flex: 1;
  max-width: 160px;
}

.currency {
  position: absolute;
  left: 0.5rem;
  top: 50%;
  transform: translateY(-50%);
  font-size: 0.9rem;
  color: #374151;
  pointer-events: none;
}

.amount-input {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  padding: 0.35rem 0.5rem 0.35rem 1.4rem;
  font-size: 0.9rem;
}

.amount-input:disabled {
  background: #f9fafb;
  color: #9ca3af;
}

.pending-check {
  display: flex;
  align-items: center;
  gap: 0.3rem;
  font-size: 0.75rem;
  color: #92400e;
  background: #fef3c7;
  padding: 0.2rem 0.5rem;
  border-radius: 4px;
  cursor: pointer;
  margin-left: auto;
  white-space: nowrap;
}

.submit-area {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 1rem;
  padding-top: 1rem;
  border-top: 1px solid #e5e7eb;
  gap: 0.75rem;
}

.submit-summary {
  font-size: 0.875rem;
  color: #374151;
  margin: 0;
}

.warn {
  color: #dc2626;
  font-size: 0.8rem;
}

.btn-confirm {
  background: var(--theme-color);
  color: #fff;
  border: none;
  border-radius: 8px;
  padding: 0.625rem 1.5rem;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  flex-shrink: 0;
}

.btn-confirm:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
