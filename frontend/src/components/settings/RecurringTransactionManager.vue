<template>
  <div class="recurring-manager">
    <div class="section-header">
      <h3>月次取引管理</h3>
      <div class="header-actions">
        <router-link to="/monthly-generate" class="btn-run"><Play :size="14" :stroke-width="1.75" /> 月次登録を実行</router-link>
        <button class="btn-add" @click="openForm()"><Plus :size="14" :stroke-width="2" /> 追加</button>
      </div>
    </div>

    <div v-if="isLoading" class="loading">読み込み中...</div>
    <EmptyState
      v-else-if="items.length === 0"
      :icon="Repeat"
      message="月次取引はまだ登録されていません"
      hint="家賃・サブスク・給与など毎月決まった取引を登録しておくと、月次登録からまとめて追加できます。"
    >
      <button class="empty-action-btn" @click="openForm()"><Plus :size="14" :stroke-width="2" /> 月次取引を追加</button>
    </EmptyState>
    <ul v-else class="item-list">
      <li v-for="item in items" :key="item.id" class="item">
        <div class="item-content">
          <div class="item-main">
            <span :class="['type-badge', item.type]">
              {{ item.type === 'income' ? '収入' : '支出' }}
            </span>
            <span class="item-desc">{{ item.description || '（説明なし）' }}</span>
          </div>
          <div class="item-sub">
            <span class="item-amount">
              {{ item.amount === 0 ? '金額未定' : `¥${item.amount.toLocaleString()}` }}
            </span>
            <span class="item-day">{{ dayLabel(item.offset_months, item.day_of_month) }}</span>
            <span v-if="item.category" class="item-meta">{{ item.category.name }}</span>
            <span v-if="item.payment_method" class="item-meta">{{ item.payment_method.name }}</span>
          </div>
        </div>
        <div class="item-actions">
          <span v-if="!item.is_active" class="inactive-badge">
            <CircleOff :size="11" :stroke-width="2" />
            無効
          </span>
          <button class="action-btn" @click="openForm(item)">編集</button>
          <button class="action-btn danger" @click="handleDelete(item.id, item.description)">削除</button>
        </div>
      </li>
    </ul>

    <!-- 追加・編集フォーム -->
    <div v-if="showForm" class="form-overlay">
      <div class="form-card">
        <h4>{{ editTarget ? '月次取引を編集' : '月次取引を追加' }}</h4>
        <form @submit.prevent="handleSubmit">
          <div class="form-group">
            <label class="form-label">説明文 <span class="required">*</span></label>
            <input
              v-model="form.description"
              type="text"
              class="form-input"
              required
              placeholder="例: 給料、家賃、{month}月利息"
            />
            <!-- 説明文に金額らしき数値がある場合の警告（金額が 0 = 未入力のときのみ） -->
            <div v-if="amountInDescription" class="desc-amount-warning">
              <span class="desc-amount-warning-text">
                <TriangleAlert :size="14" :stroke-width="1.75" />
                説明文に金額を書いていませんか？
              </span>
              <button
                type="button"
                class="desc-amount-warning-btn"
                @click="moveAmountFromDescription"
              >金額欄に移動</button>
            </div>
            <details class="var-details">
              <summary class="var-summary">テンプレート変数を表示</summary>
              <p class="hint-text form-hint">
                <code>{year}</code> 年、<code>{month}</code> 月、<code>{prev_month}</code> 前月、<code>{next_month}</code> 翌月
              </p>
            </details>
          </div>
          <div class="form-row-2">
            <div class="form-group">
              <label class="form-label">種別 <span class="required">*</span></label>
              <select v-model="form.type" class="form-input">
                <option value="income">収入</option>
                <option value="expense">支出</option>
              </select>
            </div>
            <div class="form-group">
              <label class="form-label">金額（0 = 生成時に入力）</label>
              <input
                ref="amountInputRef"
                v-model.number="form.amount"
                type="number"
                class="form-input"
                min="0"
                inputmode="numeric"
              />
            </div>
          </div>
          <div class="form-row-2">
            <div class="form-group">
              <label class="form-label">月オフセット</label>
              <select v-model.number="form.offset_months" class="form-input">
                <option :value="0">当月</option>
                <option :value="1">翌月</option>
                <option :value="2">翌々月</option>
              </select>
            </div>
            <div class="form-group">
              <label class="form-label">毎月何日 <span class="required">*</span></label>
              <select v-model.number="form.day_of_month" class="form-input">
                <option v-for="opt in dayOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
              </select>
            </div>
          </div>
          <div class="form-group">
            <label class="toggle-row">
              <button
                type="button"
                class="toggle-switch"
                :class="{ active: form.adjust_for_holiday }"
                role="switch"
                :aria-checked="form.adjust_for_holiday"
                @click="form.adjust_for_holiday = !form.adjust_for_holiday"
              >
                <span class="toggle-thumb" />
              </button>
              <span class="toggle-label">祝休の場合は翌日</span>
            </label>
          </div>
          <div class="form-group">
            <label class="form-label">カテゴリ</label>
            <select v-model="form.category_id" class="form-input">
              <option value="">なし</option>
              <option v-for="cat in masterStore.categories" :key="cat.id" :value="cat.id">
                {{ cat.name }}
              </option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">支払い方法</label>
            <select v-model="form.payment_method_id" class="form-input">
              <option value="">なし</option>
              <option
                v-for="pm in masterStore.paymentMethods"
                :key="pm.id"
                :value="pm.id"
              >
                {{ pm.name }}
              </option>
            </select>
          </div>
          <div class="form-row-2">
            <div class="form-group">
              <label class="form-label">開始日</label>
              <input v-model="form.start_date" type="date" class="form-input" />
            </div>
            <div class="form-group">
              <label class="form-label">終了日</label>
              <input v-model="form.end_date" type="date" class="form-input" />
            </div>
          </div>
          <div class="form-group">
            <label class="toggle-row">
              <button
                type="button"
                class="toggle-switch"
                :class="{ active: form.default_pending }"
                role="switch"
                :aria-checked="form.default_pending"
                @click="form.default_pending = !form.default_pending"
              >
                <span class="toggle-thumb" />
              </button>
              <span class="toggle-label">生成した取引を「保留」にする</span>
            </label>
          </div>
          <div class="form-group form-active">
            <label class="toggle-row">
              <span class="setting-label">このテンプレートで月次登録する</span>
              <span class="toggle-control">
                <button
                  type="button"
                  class="toggle-switch"
                  :class="{ active: form.is_active }"
                  role="switch"
                  :aria-checked="form.is_active"
                  @click="form.is_active = !form.is_active"
                >
                  <span class="toggle-thumb" />
                </button>
                <span class="toggle-label">{{ form.is_active ? '有効' : '無効' }}</span>
              </span>
            </label>
            <p class="hint-text form-hint">無効にすると、月次登録の実行時にこの項目はスキップされます</p>
          </div>
          <p v-if="errorMsg" class="error-msg">{{ errorMsg }}</p>
          <div class="form-actions">
            <button type="button" class="btn btn-cancel" @click="showForm = false">キャンセル</button>
            <button type="submit" class="btn btn-submit" :disabled="isSubmitting">
              {{ isSubmitting ? '保存中...' : '保存' }}
            </button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { CircleOff, Play, Plus, Repeat, TriangleAlert } from '@lucide/vue'
import { useMasterStore } from '@/stores/master'
import { useAccountStore } from '@/stores/account'
import { listRecurring, createRecurring, updateRecurring, deleteRecurring } from '@/api/recurring'
import { useConfirm } from '@/stores/confirm'
import { useToast } from '@/stores/toast'
import { useScrollLock } from '@/composables/useScrollLock'
import EmptyState from '@/components/common/EmptyState.vue'
import type { RecurringTransactionResponse } from '@/types'
import { detectAmountInDescription } from '@/utils/detectAmountInDescription'

const confirm = useConfirm()
const toast = useToast()

const masterStore = useMasterStore()
const accountStore = useAccountStore()

const items = ref<RecurringTransactionResponse[]>([])
const isLoading = ref(false)
const showForm = ref(false)
const editTarget = ref<RecurringTransactionResponse | null>(null)

// モーダル表示中は背景のスクロールをロックする
useScrollLock(showForm)
const isSubmitting = ref(false)
const errorMsg = ref('')

const form = reactive({
  description: '',
  type: 'expense' as 'income' | 'expense',
  amount: 0,
  day_of_month: 1,
  offset_months: 0,
  category_id: '',
  payment_method_id: '',
  start_date: '',
  end_date: '',
  is_active: true,
  default_pending: false,
  adjust_for_holiday: false,
})

// --- 説明文に書かれた金額の検知 ---
const amountInputRef = ref<HTMLInputElement | null>(null)

/**
 * 説明文に金額らしき数値があれば検出結果を返す。
 * 金額が既に入力されている（0 以外）場合は、説明文の数値は意図的な記述とみなして警告しない。
 */
const amountInDescription = computed(() => {
  // v-model.number は未入力時に空文字になるため、0 と空文字を「未入力」とみなす
  if (form.amount) return null
  return detectAmountInDescription(form.description)
})

/** 検出した金額を金額欄に移し、説明文からは取り除いて金額欄にフォーカスする */
function moveAmountFromDescription(): void {
  const detected = amountInDescription.value
  if (!detected) return
  form.description = detected.descriptionWithoutAmount
  form.amount = detected.amount
  nextTick(() => amountInputRef.value?.focus())
}

const dayOptions = Array.from({ length: 28 }, (_, i) => ({
  value: i + 1,
  label: `${i + 1}日`,
})).concat([{ value: 31, label: '末日' }])

function dayLabel(offsetMonths: number, dayOfMonth: number): string {
  const offsetStr = offsetMonths === 0 ? '当月' : offsetMonths === 1 ? '翌月' : '翌々月'
  const dayStr = dayOfMonth === 31 ? '末日' : `${dayOfMonth}日`
  return `${offsetStr}${dayStr}`
}

async function loadItems(): Promise<void> {
  isLoading.value = true
  try {
    items.value = await listRecurring(accountStore.currentAccountId!)
  } finally {
    isLoading.value = false
  }
}

function openForm(item?: RecurringTransactionResponse): void {
  editTarget.value = item ?? null
  form.description = item?.description ?? ''
  form.type = item?.type ?? 'expense'
  form.amount = item?.amount ?? 0
  form.day_of_month = item?.day_of_month ?? 1
  form.offset_months = item?.offset_months ?? 0
  form.category_id = item?.category_id ?? ''
  form.payment_method_id = item?.payment_method_id ?? ''
  form.start_date = item?.start_date ?? ''
  form.end_date = item?.end_date ?? ''
  form.is_active = item?.is_active ?? true
  form.default_pending = item?.default_pending ?? false
  form.adjust_for_holiday = item?.adjust_for_holiday ?? false
  errorMsg.value = ''
  showForm.value = true
}

async function handleSubmit(): Promise<void> {
  isSubmitting.value = true
  errorMsg.value = ''
  try {
    const data = {
      description: form.description,
      type: form.type,
      amount: form.amount,
      day_of_month: form.day_of_month,
      offset_months: form.offset_months,
      category_id: form.category_id || null,
      payment_method_id: form.payment_method_id || null,
      start_date: form.start_date || null,
      end_date: form.end_date || null,
      is_active: form.is_active,
      default_pending: form.default_pending,
      adjust_for_holiday: form.adjust_for_holiday,
    }
    if (editTarget.value) {
      await updateRecurring(accountStore.currentAccountId!, editTarget.value.id, data)
    } else {
      await createRecurring(accountStore.currentAccountId!, data)
    }
    await loadItems()
    showForm.value = false
  } catch {
    errorMsg.value = '保存に失敗しました'
  } finally {
    isSubmitting.value = false
  }
}

async function handleDelete(id: string, description: string): Promise<void> {
  if (!await confirm(`「${description || '（説明なし）'}」を削除しますか？`, { dangerous: true })) return
  try {
    await deleteRecurring(accountStore.currentAccountId!, id)
    await loadItems()
  } catch {
    toast('削除に失敗しました', 'error')
  }
}

onMounted(async () => {
  if (!masterStore.isLoaded) {
    await masterStore.fetchAll()
  }
  await loadItems()
})
</script>

<style scoped>
.recurring-manager {
  background: #fff;
  border-radius: 12px;
  padding: 1.25rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.5rem;
}

.section-header h3 {
  font-size: 0.95rem;
  font-weight: 700;
  margin: 0;
  color: #111827;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.btn-run {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  background: #059669;
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.4rem 0.75rem;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
  text-decoration: none;
  white-space: nowrap;
}

.btn-run:hover {
  background: #047857;
}

.btn-add {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  background: var(--theme-color);
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.4rem 0.75rem;
  font-size: 0.8rem;
  cursor: pointer;
}

.hint-text {
  font-size: 0.75rem;
  color: #6b7280;
  margin: 0 0 0.75rem;
}

.hint-text code {
  background: #f3f4f6;
  padding: 0.1rem 0.3rem;
  border-radius: 3px;
  font-size: 0.72rem;
}

.form-hint {
  margin: 0.35rem 0 0;
}

.var-details {
  margin-top: 0.35rem;
}

.desc-amount-warning {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem 0.5rem;
  margin-top: 0.35rem;
  font-size: 0.78rem;
  color: #d97706;
}

.desc-amount-warning-text {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  min-width: 0;
  overflow-wrap: anywhere;
}

.desc-amount-warning-btn {
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 6px;
  color: #b45309;
  font-size: 0.78rem;
  font-weight: 600;
  padding: 0.2rem 0.6rem;
  cursor: pointer;
  white-space: nowrap;
}

.desc-amount-warning-btn:hover {
  background: #fef3c7;
}

.var-summary {
  font-size: 0.75rem;
  color: #6b7280;
  cursor: pointer;
  width: fit-content;
}

.var-summary:hover {
  color: #374151;
}

.var-details .form-hint {
  margin-top: 0.35rem;
}

.loading {
  font-size: 0.85rem;
  color: #6b7280;
  padding: 0.5rem 0;
}

.item-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0;
}

.item {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.625rem 0;
  border-bottom: 1px solid #f3f4f6;
}

.item:last-child {
  border-bottom: none;
}

.item-content {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
}

.item-main {
  display: flex;
  align-items: center;
  gap: 0.5rem;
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

.item-desc {
  font-size: 0.875rem;
  color: #111827;
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inactive-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.2rem;
  font-size: 0.65rem;
  font-weight: 600;
  color: #9ca3af;
  border: 1px solid #e5e7eb;
  border-radius: 99px;
  padding: 0.15rem 0.5rem;
  flex-shrink: 0;
}

.item-sub {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  align-items: center;
}

.item-amount,
.item-day,
.item-meta {
  font-size: 0.75rem;
  color: #6b7280;
}

.item-amount {
  font-weight: 600;
  color: #374151;
}

.item-actions {
  display: flex;
  gap: 0.5rem;
  flex-shrink: 0;
}

.action-btn {
  background: none;
  border: 1px solid #d1d5db;
  border-radius: 4px;
  padding: 0.2rem 0.6rem;
  font-size: 0.75rem;
  color: #374151;
  cursor: pointer;
}

.action-btn.danger {
  color: #dc2626;
  border-color: #fca5a5;
}

.action-btn:hover {
  background: #f3f4f6;
}

.action-btn.danger:hover {
  background: #fef2f2;
}

/* フォームオーバーレイ */
.form-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 300;
  padding: 1rem;
}

.form-card {
  background: #fff;
  border-radius: 12px;
  padding: 1.5rem;
  width: 100%;
  max-width: 440px;
  max-height: 90vh;
  overflow-y: auto;
}

.form-card h4 {
  margin: 0 0 1rem;
  font-size: 1rem;
  font-weight: 700;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  margin-bottom: 0.75rem;
}

.form-row-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.form-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: #374151;
}

.required {
  color: #dc2626;
}

.form-input {
  border: 1px solid #d1d5db;
  border-radius: 6px;
  padding: 0.5rem 0.625rem;
  font-size: 0.9rem;
  width: 100%;
  box-sizing: border-box;
}

.form-active {
  padding-top: 0.5rem;
  border-top: 1px solid #f3f4f6;
}

.toggle-row {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  cursor: default;
}

.toggle-switch {
  position: relative;
  width: 2.4rem;
  height: 1.3rem;
  border-radius: 99px;
  border: none;
  background: #d1d5db;
  cursor: pointer;
  padding: 0;
  transition: background 0.2s;
  flex-shrink: 0;
}

.toggle-switch.active {
  background: var(--theme-color);
}

.toggle-thumb {
  position: absolute;
  top: 0.15rem;
  left: 0.15rem;
  width: 1rem;
  height: 1rem;
  border-radius: 50%;
  background: #fff;
  transition: left 0.2s;
}

.toggle-switch.active .toggle-thumb {
  left: 1.25rem;
}

.toggle-label {
  font-size: 0.8rem;
  color: #374151;
}

.setting-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: #374151;
}

.form-active .toggle-row {
  justify-content: space-between;
}

.toggle-control {
  display: flex;
  align-items: center;
  gap: 0.6rem;
}

.error-msg {
  font-size: 0.8rem;
  color: #dc2626;
  background: #fef2f2;
  padding: 0.4rem 0.6rem;
  border-radius: 4px;
}

.form-actions {
  display: flex;
  gap: 0.5rem;
  margin-top: 1rem;
}

.btn {
  flex: 1;
  padding: 0.625rem;
  border-radius: 6px;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  border: none;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-cancel {
  background: #f3f4f6;
  color: #374151;
}

.btn-submit {
  background: var(--theme-color);
  color: #fff;
}
</style>
