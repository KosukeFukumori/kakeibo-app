/** システム情報 API */

import { apiClient } from './client'

export interface SystemWarning {
  type: string
  message: string
}

interface SystemWarningsResponse {
  warnings: SystemWarning[]
}

export async function getSystemWarnings(): Promise<SystemWarning[]> {
  const res = await apiClient.get<SystemWarningsResponse>('/api/system/warnings')
  return res.data.warnings
}

export interface VersionInfo {
  /** コミットハッシュ（短縮形）をベースとしたバージョン名 */
  version: string
  /** ビルド日時（ISO 8601, UTC） */
  buildTime: string
}

interface VersionInfoResponse {
  version: string
  build_time: string
}

/** バックエンド（フロントエンド同梱）のビルド情報を取得する */
export async function getVersionInfo(): Promise<VersionInfo> {
  const res = await apiClient.get<VersionInfoResponse>('/api/system/version')
  return { version: res.data.version, buildTime: res.data.build_time }
}
