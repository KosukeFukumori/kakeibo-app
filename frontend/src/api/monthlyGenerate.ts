/** 月次一括生成 API */

import { apiClient } from './client'
import type {
  MonthlyGenerateConfirmRequest,
  MonthlyGenerateConfirmResponse,
  MonthlyGeneratePreviewResponse,
} from '@/types'

/** 指定月のプレビューを取得する */
export async function previewMonthlyGenerate(
  accountId: string,
  month: string,
): Promise<MonthlyGeneratePreviewResponse> {
  const res = await apiClient.get(`/api/accounts/${accountId}/monthly-generate/preview`, {
    params: { month },
  })
  return res.data
}

/** 月次一括生成を確定して取引を登録する */
export async function confirmMonthlyGenerate(
  accountId: string,
  request: MonthlyGenerateConfirmRequest,
): Promise<MonthlyGenerateConfirmResponse> {
  const res = await apiClient.post(
    `/api/accounts/${accountId}/monthly-generate/confirm`,
    request,
  )
  return res.data
}
