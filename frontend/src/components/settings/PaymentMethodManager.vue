<template>
  <div class="payment-method-manager">
    <div class="section-header">
      <h3>支払い方法管理</h3>
      <button class="btn-add" @click="openForm()">+ 追加</button>
    </div>

    <draggable
      v-model="paymentMethodList"
      item-key="id"
      handle=".drag-handle"
      tag="ul"
      class="item-list"
      :animation="150"
      :delay="200"
      :delay-on-touch-only="true"
      @end="onSortEnd"
    >
      <template #item="{ element: method }">
        <li class="item" :class="{ inactive: !method.is_active }">
          <span class="drag-handle" title="ドラッグして並び替え">⠿</span>
          <div class="item-info">
            <div class="item-text">
              <span class="item-name">{{ method.name }}</span>
              <span class="item-type">{{ typeLabel(method.type) }}</span>
              <span v-if="method.type === 'credit_card' && method.closing_day" class="item-detail">
                締め:{{ closingDayLabel(method.closing_day) }} / 引落:{{ offsetLabel(method.settlement_offset_months) }} {{ method.settlement_day }}日
              </span>
              <span v-if="method.annual_usage_tracking" class="item-detail annual-badge">
                <ChartColumn :size="12" :stroke-width="1.75" /> 年間集計: {{ method.annual_usage_start_month }}月{{ method.annual_usage_start_day }}日〜
              </span>
            </div>
          </div>
          <div class="item-actions">
            <span v-if="!method.is_active" class="inactive-badge">無効</span>
            <button class="action-btn" @click="openForm(method)">編集</button>
            <button class="action-btn danger" @click="handleDelete(method.id, method.name)">削除</button>
          </div>
        </li>
      </template>
    </draggable>

    <!-- 追加・編集フォーム -->
    <div v-if="showForm" class="form-overlay">
      <div class="form-card">
        <h4>{{ editTarget ? '支払い方法を編集' : '支払い方法を追加' }}</h4>
        <form @submit.prevent="handleSubmit">
          <div class="form-group">
            <label class="form-label">名前 <span class="required">*</span></label>
            <input v-model="form.name" type="text" class="form-input" required maxlength="100" />
          </div>
          <div class="form-group">
            <label class="form-label">種類 <span class="required">*</span></label>
            <select v-model="form.type" class="form-input">
              <option value="cash">現金</option>
              <option value="credit_card">クレジットカード</option>
              <option value="debit_card">デビットカード</option>
              <option value="bank_transfer">銀行振込</option>
              <option value="direct_debit">口座引落</option>
              <option value="prepaid">プリペイド</option>
            </select>
          </div>

          <!-- クレカ設定 -->
          <template v-if="form.type === 'credit_card'">
            <div class="form-group">
              <label class="form-label">締め日（毎月） <span class="required">*</span></label>
              <select v-model.number="form.closing_day" class="form-input">
                <option :value="null">---</option>
                <option v-for="day in closingDayOptions" :key="day.value" :value="day.value">{{ day.label }}</option>
              </select>
            </div>
            <div class="form-row-2col">
              <div class="form-group">
                <label class="form-label">引き落とし月 <span class="required">*</span></label>
                <select v-model="form.settlement_offset_months" class="form-input">
                  <option :value="null">---</option>
                  <option :value="0">当月</option>
                  <option :value="1">翌月</option>
                  <option :value="2">翌々月</option>
                </select>
              </div>
              <div class="form-group">
                <label class="form-label">引き落とし日 <span class="required">*</span></label>
                <input v-model.number="form.settlement_day" type="number" class="form-input" min="1" max="31" placeholder="例: 27" />
              </div>
            </div>
            <div class="form-group checkbox-group">
              <label>
                <input v-model="form.adjust_for_holiday" type="checkbox" />
                土日祝の場合は翌営業日に引き落とし
              </label>
            </div>
          </template>

          <!-- 年間利用額集計（カード系のみ） -->
          <template v-if="form.type === 'credit_card' || form.type === 'debit_card'">
            <div class="form-group checkbox-group">
              <label>
                <input v-model="form.annual_usage_tracking" type="checkbox" />
                年間利用額を集計する
              </label>
            </div>
            <template v-if="form.annual_usage_tracking">
              <div class="form-row-2col">
                <div class="form-group">
                  <label class="form-label">集計開始月 <span class="required">*</span></label>
                  <select v-model.number="form.annual_usage_start_month" class="form-input">
                    <option :value="null">---</option>
                    <option v-for="m in 12" :key="m" :value="m">{{ m }}月</option>
                  </select>
                </div>
                <div class="form-group">
                  <label class="form-label">集計開始日 <span class="required">*</span></label>
                  <input v-model.number="form.annual_usage_start_day" type="number" class="form-input" min="1" max="31" placeholder="例: 1" />
                </div>
              </div>
            </template>
          </template>

          <div class="form-group checkbox-group">
            <label>
              <input v-model="form.is_active" type="checkbox" />
              有効にする
            </label>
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
import { computed, reactive, ref } from 'vue'
import { ChartColumn } from '@lucide/vue'
import draggable from 'vuedraggable'
import { useMasterStore } from '@/stores/master'
import { useConfirm } from '@/stores/confirm'
import { useToast } from '@/stores/toast'
import { useScrollLock } from '@/composables/useScrollLock'
import type { PaymentMethodResponse, PaymentMethodType } from '@/types'

const confirm = useConfirm()
const toast = useToast()

const masterStore = useMasterStore()

// ---- フォーム ----
const showForm = ref(false)
const editTarget = ref<PaymentMethodResponse | null>(null)
const isSubmitting = ref(false)

// モーダル表示中は背景のスクロールをロックする
useScrollLock(showForm)
const errorMsg = ref('')

const form = reactive({
  name: '',
  type: 'cash' as PaymentMethodType,
  closing_day: null as number | null,
  settlement_day: null as number | null,
  settlement_offset_months: null as number | null,
  sort_order: 0,
  is_active: true,
  adjust_for_holiday: false,
  annual_usage_tracking: false,
  annual_usage_start_month: null as number | null,
  annual_usage_start_day: null as number | null,
})

function offsetLabel(offset: number | null | undefined): string {
  if (offset === 0) return '当月'
  if (offset === 1) return '翌月'
  if (offset === 2) return '翌々月'
  return ''
}

function typeLabel(type: string): string {
  const labels: Record<string, string> = {
    cash: '現金',
    credit_card: 'クレジットカード',
    debit_card: 'デビットカード',
    bank_transfer: '銀行振込',
    direct_debit: '口座引落',
    prepaid: 'プリペイド',
  }
  return labels[type] ?? type
}

const closingDayOptions = Array.from({ length: 28 }, (_, i) => ({
  value: i + 1,
  label: `${i + 1}日`,
})).concat([{ value: 31, label: '月末' }])

function closingDayLabel(day: number | null | undefined): string {
  if (day === null || day === undefined) return ''
  return day >= 29 ? '月末' : `${day}日`
}

function openForm(method?: PaymentMethodResponse): void {
  editTarget.value = method ?? null
  form.name = method?.name ?? ''
  form.type = (method?.type ?? 'cash') as PaymentMethodType
  const cd = method?.closing_day ?? null
  form.closing_day = cd !== null && cd > 28 ? 31 : cd
  form.settlement_day = method?.settlement_day ?? null
  form.settlement_offset_months = method?.settlement_offset_months ?? null
  form.sort_order = method?.sort_order ?? masterStore.paymentMethods.length
  form.is_active = method?.is_active ?? true
  form.adjust_for_holiday = method?.adjust_for_holiday ?? false
  form.annual_usage_tracking = method?.annual_usage_tracking ?? false
  form.annual_usage_start_month = method?.annual_usage_start_month ?? null
  form.annual_usage_start_day = method?.annual_usage_start_day ?? null
  errorMsg.value = ''
  showForm.value = true
}

async function handleSubmit(): Promise<void> {
  isSubmitting.value = true
  errorMsg.value = ''
  if (form.type === 'credit_card') {
    if (!form.closing_day || form.settlement_offset_months === null || !form.settlement_day) {
      errorMsg.value = '締め日・引き落とし月・引き落とし日はすべて必須です'
      isSubmitting.value = false
      return
    }
  }
  const isCardType = form.type === 'credit_card' || form.type === 'debit_card'
  if (isCardType && form.annual_usage_tracking) {
    if (!form.annual_usage_start_month || !form.annual_usage_start_day) {
      errorMsg.value = '年間利用額集計の開始月・開始日はすべて必須です'
      isSubmitting.value = false
      return
    }
  }
  try {
    const data = {
      name: form.name,
      type: form.type,
      closing_day: form.type === 'credit_card' ? (form.closing_day ?? null) : null,
      settlement_day: form.type === 'credit_card' ? (form.settlement_day ?? null) : null,
      settlement_offset_months: form.type === 'credit_card' ? (form.settlement_offset_months ?? null) : null,
      sort_order: form.sort_order,
      is_active: form.is_active,
      adjust_for_holiday: form.type === 'credit_card' ? form.adjust_for_holiday : false,
      annual_usage_tracking: isCardType ? form.annual_usage_tracking : false,
      annual_usage_start_month: isCardType && form.annual_usage_tracking ? (form.annual_usage_start_month ?? null) : null,
      annual_usage_start_day: isCardType && form.annual_usage_tracking ? (form.annual_usage_start_day ?? null) : null,
    }
    if (editTarget.value) {
      await masterStore.editPaymentMethod(editTarget.value.id, data)
    } else {
      await masterStore.addPaymentMethod(data)
    }
    showForm.value = false
  } catch {
    errorMsg.value = '保存に失敗しました'
  } finally {
    isSubmitting.value = false
  }
}

async function handleDelete(id: string, name: string): Promise<void> {
  if (!await confirm(`「${name}」を削除しますか？`, { dangerous: true })) return
  try {
    await masterStore.removePaymentMethod(id)
  } catch {
    toast('削除に失敗しました', 'error')
  }
}

// ---- ドラッグ&ドロップ ----
const paymentMethodList = computed({
  get: () => masterStore.paymentMethods,
  set: (val) => { masterStore.paymentMethods = val },
})

async function onSortEnd(): Promise<void> {
  await masterStore.reorderPaymentMethodsList(masterStore.paymentMethods.map((m) => m.id))
}
</script>

<style scoped>
.payment-method-manager {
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

.section-header h3 {
  font-size: 0.95rem;
  font-weight: 700;
  margin: 0;
  color: #111827;
}

.btn-add {
  background: var(--theme-color);
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.4rem 0.75rem;
  font-size: 0.8rem;
  cursor: pointer;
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
  justify-content: space-between;
  padding: 0.75rem 0;
  border-bottom: 1px solid #f3f4f6;
  border-top: 2px solid transparent;
  transition: background 0.1s;
  cursor: default;
}

.item:last-child {
  border-bottom: none;
}

.item.inactive {
  opacity: 0.5;
}

.drag-handle {
  font-size: 1.1rem;
  color: #d1d5db;
  cursor: grab;
  padding: 0 0.4rem 0 0;
  flex-shrink: 0;
  user-select: none;
  line-height: 1;
}

.drag-handle:active {
  cursor: grabbing;
}

.item-info {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  flex: 1;
  min-width: 0;
}

.item-text {
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
}

.item-name {
  font-size: 0.9rem;
  color: #111827;
  font-weight: 500;
}

.item-type {
  font-size: 0.7rem;
  color: #6b7280;
}

.item-detail {
  font-size: 0.65rem;
  color: #9ca3af;
}

.annual-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.2rem;
}

.item-actions {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  flex-shrink: 0;
}

.inactive-badge {
  font-size: 0.65rem;
  background: #f3f4f6;
  color: #6b7280;
  border-radius: 4px;
  padding: 0.1rem 0.4rem;
}

.action-btn {
  background: none;
  border: 1px solid #d1d5db;
  border-radius: 4px;
  padding: 0.25rem 0.6rem;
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
  overflow-y: auto;
  animation: overlayFadeIn 0.2s ease;
}

@keyframes overlayFadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

.form-card {
  background: #fff;
  border-radius: 12px;
  padding: 1.5rem;
  width: 100%;
  max-width: 420px;
  animation: cardScaleIn 0.2s ease;
}

@keyframes cardScaleIn {
  from { opacity: 0; transform: scale(0.96) translateY(-8px); }
  to { opacity: 1; transform: scale(1) translateY(0); }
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

.checkbox-group label {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.875rem;
  cursor: pointer;
}

.form-hint {
  font-size: 0.75rem;
  color: #9ca3af;
  margin: 0.15rem 0 0;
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

.form-row-2col {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.form-row-2col .form-group {
  margin-bottom: 0;
}

@media (max-width: 360px) {
  .form-row-2col {
    grid-template-columns: 1fr;
  }
}
</style>
