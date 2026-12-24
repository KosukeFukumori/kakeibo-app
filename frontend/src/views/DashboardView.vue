<template>
  <div class="dashboard">
    <DashboardSkeleton v-if="isLoading" />

    <template v-else>
      <!-- 残高カード -->
      <BalanceCard v-if="balance" :balance="balance" />
      <ErrorRetry
        v-else
        message="残高を読み込めませんでした"
        :retrying="isRetrying"
        @retry="retry"
      />

      <!-- 今月の収支サマリー -->
      <MonthlySummary v-if="monthlySummary" :summary="monthlySummary" />
      <ErrorRetry
        v-else
        message="今月の収支を読み込めませんでした"
        :retrying="isRetrying"
        @retry="retry"
      />

      <!-- カード年間利用額 -->
      <AnnualUsageCard :items="annualUsageItems" />

      <!-- 確認が必要なものがない場合は、確認済みであることを伝えて安心させる -->
      <div v-if="isAllClear" class="all-clear" role="status">
        <span class="all-clear-icon" aria-hidden="true"><CircleCheck :size="20" :stroke-width="2" /></span>
        <div class="all-clear-body">
          <p class="all-clear-title">確認が必要な取引はありません</p>
          <p class="all-clear-desc">未確定の取引・未照合のカード集計はすべて片付いています</p>
        </div>
      </div>
      <ErrorRetry
        v-else-if="attentionLoadFailed"
        message="未確認の取引・未照合のカード集計を確認できませんでした"
        :retrying="isRetrying"
        @retry="retry"
      />

      <!-- 未確認取引 -->
      <div v-if="pendingTransactions.length > 0" class="pending-section">
        <div class="section-header">
          <h3 class="section-title warning">
            未確認の取引 ({{ pendingTransactions.length }}件)
            <HelpTip label="未確認の取引">
              金額や日付がまだ確定していない「未確定」の取引です。明細などで確認できたら、開いて「確定済み」に変更してください。
            </HelpTip>
          </h3>
        </div>
        <ul class="transaction-list pending-list">
          <li
            v-for="tx in pendingTransactions"
            :key="tx.id"
            class="transaction-item pending clickable"
            @click="openEditForm(tx)"
          >
            <div class="tx-info">
              <span class="tx-date">{{ formatDate(tx.transaction_date) }}</span>
              <span class="tx-desc">{{ tx.description || '(メモなし)' }}</span>
              <span v-if="tx.category" class="tx-category">{{ tx.category.name }}</span>
            </div>
            <div class="tx-right">
              <span class="tx-amount" :class="tx.type">
                {{ formatTransactionAmount(tx.type, tx.amount) }}
              </span>
              <span v-if="tx.payment_method" class="tx-method">
                {{ tx.payment_method.name }}
              </span>
              <span class="pending-badge">未確定</span>
            </div>
          </li>
        </ul>
      </div>

      <!-- 未照合カード集計 -->
      <div v-if="unreconciledSettlements.length > 0" class="unreconciled-section">
        <div class="section-header">
          <h3 class="section-title violet">
            未照合のカード集計 ({{ unreconciledSettlements.length }}件)
            <HelpTip label="未照合のカード集計">
              カードの引き落とし額を、カード会社の明細とまだ突き合わせていないものです。金額が一致したら、取引一覧の口座変動ベースで展開して「照合済にする」を押してください。
            </HelpTip>
          </h3>
        </div>
        <ul class="transaction-list unreconciled-list">
          <li
            v-for="sg in unreconciledSettlements"
            :key="sg.settlement_period_id ?? `${sg.payment_method_id}-${sg.settlement_date}`"
            class="transaction-item unreconciled clickable"
            @click="openSettlement(sg)"
          >
            <div class="tx-info">
              <span class="tx-date">{{ formatDate(sg.settlement_date) }}</span>
              <span class="tx-desc">{{ sg.payment_method_name }}</span>
            </div>
            <div class="tx-right">
              <span class="tx-amount expense">
                {{ formatTransactionAmount('expense', sg.total_amount) }}
              </span>
              <span class="unreconciled-badge">未照合</span>
            </div>
          </li>
        </ul>
      </div>
    </template>

    <!-- 取引編集モーダル -->
    <TransactionForm
      v-if="showForm"
      :transaction="editTarget"
      @close="closeForm"
      @saved="onFormDone"
      @deleted="onFormDone"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { CircleCheck } from '@lucide/vue'
import { useTransactionStore } from '@/stores/transactions'
import { useMasterStore } from '@/stores/master'
import BalanceCard from '@/components/dashboard/BalanceCard.vue'
import MonthlySummary from '@/components/dashboard/MonthlySummary.vue'
import AnnualUsageCard from '@/components/dashboard/AnnualUsageCard.vue'
import TransactionForm from '@/components/transaction/TransactionForm.vue'
import DashboardSkeleton from '@/components/dashboard/DashboardSkeleton.vue'
import ErrorRetry from '@/components/common/ErrorRetry.vue'
import HelpTip from '@/components/common/HelpTip.vue'
import { toMonthStr, formatDate, formatTransactionAmount } from '@/utils/format'
import { listPendingTransactions } from '@/api/transactions'
import { listSettlements } from '@/api/settlements'
import { getAnnualUsage } from '@/api/balance'
import { useAccountStore } from '@/stores/account'
import type { AnnualUsageItem, SettlementGroup, TransactionResponse } from '@/types'

const router = useRouter()
const transactionStore = useTransactionStore()
const masterStore = useMasterStore()
const accountStore = useAccountStore()
const isLoading = ref(true)
const isRetrying = ref(false)
const showForm = ref(false)
const editTarget = ref<TransactionResponse | null>(null)
const pendingTransactions = ref<TransactionResponse[]>([])
const unreconciledSettlements = ref<SettlementGroup[]>([])
const annualUsageItems = ref<AnnualUsageItem[]>([])
/** 未確認取引・未照合集計の取得に失敗したか（失敗時に「問題なし」と誤って表示しないため） */
const pendingLoadFailed = ref(false)
const unreconciledLoadFailed = ref(false)
const attentionLoadFailed = computed(() => pendingLoadFailed.value || unreconciledLoadFailed.value)

const isAllClear = computed(() =>
  !attentionLoadFailed.value &&
  pendingTransactions.value.length === 0 &&
  unreconciledSettlements.value.length === 0,
)

const balance = computed(() => transactionStore.balance)
const monthlySummary = computed(() => transactionStore.monthlySummary)

const currentMonth = toMonthStr(new Date())

function openEditForm(tx: TransactionResponse): void {
  editTarget.value = tx
  showForm.value = true
}

function closeForm(): void {
  showForm.value = false
  editTarget.value = null
}

async function onFormDone(): Promise<void> {
  closeForm()
  await refreshAll()
}

async function refreshAll(): Promise<void> {
  // 一部が失敗しても他のカードは表示する（失敗したカードには再読み込みボタンを出す）
  await Promise.allSettled([
    transactionStore.fetchBalance(),
    transactionStore.fetchByDate(currentMonth),
    transactionStore.fetchMonthlySummary(currentMonth),
    fetchPending(),
    fetchUnreconciled(),
    fetchAnnualUsage(),
  ])
}

async function fetchPending(): Promise<void> {
  try {
    pendingTransactions.value = await listPendingTransactions(accountStore.currentAccountId!)
    pendingLoadFailed.value = false
  } catch {
    pendingTransactions.value = []
    pendingLoadFailed.value = true
  }
}

async function fetchUnreconciled(): Promise<void> {
  try {
    const all = await listSettlements(accountStore.currentAccountId!, { reconciled: false })
    unreconciledSettlements.value = all.sort((a, b) =>
      a.settlement_date.localeCompare(b.settlement_date),
    )
    unreconciledLoadFailed.value = false
  } catch {
    unreconciledSettlements.value = []
    unreconciledLoadFailed.value = true
  }
}

function openSettlement(sg: SettlementGroup): void {
  const month = sg.year_month ?? sg.settlement_date.slice(0, 7)
  router.push({
    path: '/transactions',
    query: {
      month,
      view: 'settlement',
      ...(sg.settlement_period_id ? { expand: sg.settlement_period_id } : {}),
    },
  })
}

async function fetchAnnualUsage(): Promise<void> {
  try {
    annualUsageItems.value = await getAnnualUsage(accountStore.currentAccountId!)
  } catch {
    annualUsageItems.value = []
  }
}

// 「元に戻す」など画面外で取引が変わったら再取得する
watch(() => transactionStore.changeRevision, refreshAll)

async function retry(): Promise<void> {
  isRetrying.value = true
  try {
    await refreshAll()
  } finally {
    isRetrying.value = false
  }
}

onMounted(async () => {
  isLoading.value = true
  try {
    await Promise.allSettled([
      refreshAll(),
      masterStore.isLoaded ? Promise.resolve() : masterStore.fetchAll(),
    ])
  } finally {
    isLoading.value = false
  }
})
</script>

<style scoped>
.dashboard {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.pending-section {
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

.section-title {
  font-size: 0.9rem;
  font-weight: 600;
  color: #374151;
  margin: 0;
}

.section-title.warning {
  color: #d97706;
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

/* 未照合セクション（黄色＝未確定と区別するため紫系を使用） */
.unreconciled-section {
  background: #fff;
  border-radius: 12px;
  padding: 1.25rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.all-clear {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  background: #fff;
  border-radius: 12px;
  padding: 1rem 1.25rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.all-clear-icon {
  display: inline-flex;
  flex-shrink: 0;
  color: #059669;
}

.all-clear-body {
  min-width: 0;
}

.all-clear-title {
  margin: 0;
  font-size: 0.9rem;
  font-weight: 600;
  color: #374151;
}

.all-clear-desc {
  margin: 0.15rem 0 0;
  font-size: 0.75rem;
  color: #6b7280;
}

.section-title.violet {
  color: #7c3aed;
}

.unreconciled-list {
  border: 1px solid #ddd6fe;
  border-radius: 8px;
  padding: 0.5rem;
  background: #f5f3ff;
}

.unreconciled-badge {
  font-size: 0.65rem;
  background: #ddd6fe;
  color: #5b21b6;
  border-radius: 4px;
  padding: 0.1rem 0.4rem;
}

</style>
