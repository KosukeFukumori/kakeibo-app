/** 残高 API */

import { apiClient } from './client'
import type {
  AnnualUsageItem,
  BalanceResponse,
  MonthlyOverviewResponse,
  MonthlySummaryResponse,
} from '@/types'

/** 口座残高・カード引落待ち・引き落とし後残高を取得する */
export async function getBalance(accountId: string): Promise<BalanceResponse> {
  const res = await apiClient.get(`/api/accounts/${accountId}/balance`)
  return res.data
}

/** 指定月の月初残高を取得する */
export async function getBalanceAtMonthStart(accountId: string, month: string): Promise<number> {
  const res = await apiClient.get(`/api/accounts/${accountId}/balance/at-month-start`, {
    params: { month },
  })
  return res.data.balance as number
}

/** 月次収支サマリーを取得する */
export async function getMonthlySummary(
  accountId: string,
  month: string,
): Promise<MonthlySummaryResponse> {
  const res = await apiClient.get(`/api/accounts/${accountId}/reports/monthly-summary`, {
    params: { month },
  })
  return res.data
}

/** 指定月の詳細集計レポートを取得する */
export async function getMonthlyOverview(
  accountId: string,
  month: string,
  averageMonths: number,
): Promise<MonthlyOverviewResponse> {
  const res = await apiClient.get(`/api/accounts/${accountId}/reports/monthly-overview`, {
    params: { month, average_months: averageMonths },
  })
  return res.data
}

/** カード別年間利用額を取得する */
export async function getAnnualUsage(accountId: string): Promise<AnnualUsageItem[]> {
  const res = await apiClient.get(`/api/accounts/${accountId}/balance/annual-usage`)
  return res.data
}
