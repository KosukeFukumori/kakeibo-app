/** 月次登録リマインダー非表示設定 API */

import { apiClient } from './client'

export type ReminderReason = 'dismissed' | 'registered'

export interface ReminderStatusResponse {
  suppressed: boolean
  reason: ReminderReason | null
}

/** 指定月・口座のリマインダーが非表示設定されているか確認する */
export async function getReminderStatus(
  accountId: string,
  month: string,
): Promise<ReminderStatusResponse> {
  const res = await apiClient.get(`/api/accounts/${accountId}/recurring-reminder/status`, {
    params: { month },
  })
  return res.data
}

/** 指定月・口座のリマインダーを非表示設定にする */
export async function suppressReminder(
  accountId: string,
  month: string,
  reason: ReminderReason,
): Promise<void> {
  await apiClient.post(`/api/accounts/${accountId}/recurring-reminder/suppress`, { month, reason })
}
