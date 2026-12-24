<template>
  <div class="balance-card">
    <div class="balance-top">
      <div class="balance-item">
        <span class="label">
          現在の口座残高
          <HelpTip label="現在の口座残高">
            今日までの収入から、口座から引き落とし済みの支出を差し引いた、いま口座にあるはずの金額です。カード払いは引き落とし日が来るまで含みません。
          </HelpTip>
        </span>
        <span class="amount" :class="balance.current_balance >= 0 ? 'positive' : 'negative'">
          {{ formatCurrency(balance.current_balance) }}
        </span>
      </div>
      <div class="vdivider"></div>
      <div class="balance-item">
        <span class="label">
          実残高
          <HelpTip label="実残高" align="right">
            現在の口座残高から「今後の支払い」を引き、「今後の収入」を足した金額です。登録済みの予定がすべて済んだあとに残る見込み額で、自由に使えるお金の目安になります。
          </HelpTip>
        </span>
        <span class="amount" :class="balance.actual_balance >= 0 ? 'positive' : 'negative'">
          {{ formatCurrency(balance.actual_balance) }}
        </span>
      </div>
    </div>
    <div class="balance-sub">
      <div class="balance-item">
        <span class="label">
          今後の支払い
          <HelpTip label="今後の支払い">
            明日以降に口座から出ていく予定の支出です。まだ引き落とされていないカード利用分と、日付が先の支出を含みます。プリペイド払いは含みません。
          </HelpTip>
        </span>
        <span class="sub-amount">-{{ formatCurrency(balance.future_payments) }}</span>
      </div>
      <div class="vdivider"></div>
      <div class="balance-item">
        <span class="label">
          今後の収入
          <HelpTip label="今後の収入" align="right">
            日付が明日以降になっている収入の合計です。
          </HelpTip>
        </span>
        <span class="sub-amount">+{{ formatCurrency(balance.future_income) }}</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { formatCurrency } from '@/utils/format'
import HelpTip from '@/components/common/HelpTip.vue'
import type { BalanceResponse } from '@/types'

defineProps<{
  balance: BalanceResponse
}>()
</script>

<style scoped>
.balance-card {
  background: linear-gradient(135deg, var(--theme-color) 0%, var(--theme-color-dark) 100%);
  color: #fff;
  border-radius: 12px;
  padding: 1.25rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.balance-top {
  display: grid;
  grid-template-columns: 1fr 1px 1fr;
  gap: 1rem;
  align-items: center;
}

.balance-sub {
  display: grid;
  grid-template-columns: 1fr 1px 1fr;
  gap: 1rem;
  align-items: center;
  background: rgba(255, 255, 255, 0.15);
  border-radius: 8px;
  padding: 0.75rem;
}

.balance-item {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.vdivider {
  width: 1px;
  height: 2rem;
  background: rgba(255, 255, 255, 0.3);
  justify-self: center;
}

.label {
  font-size: 0.75rem;
  color: rgba(255, 255, 255, 0.85);
}

.balance-sub .label {
  font-size: 0.7rem;
  color: rgba(255, 255, 255, 0.75);
}

.amount {
  font-size: 1.75rem;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.sub-amount {
  font-size: 1rem;
  font-weight: 600;
}
</style>
