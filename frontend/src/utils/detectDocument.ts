import type { Point } from './perspectiveWarp'
import { apiClient } from '@/api/client'

/**
 * サーバー側で画像からドキュメント（レシート）の四隅を検出して返す。
 * 検出できない場合はデフォルト（画像全体の少し内側）を返す。
 */
export async function detectDocumentEdges(
  imageFile: File,
  imageWidth: number,
  imageHeight: number,
  accountId?: string,
): Promise<[Point, Point, Point, Point]> {
  const defaultCorners: [Point, Point, Point, Point] = [
    { x: Math.round(imageWidth * 0.05), y: Math.round(imageHeight * 0.05) },
    { x: Math.round(imageWidth * 0.95), y: Math.round(imageHeight * 0.05) },
    { x: Math.round(imageWidth * 0.95), y: Math.round(imageHeight * 0.95) },
    { x: Math.round(imageWidth * 0.05), y: Math.round(imageHeight * 0.95) },
  ]

  if (!accountId) return defaultCorners

  try {
    const formData = new FormData()
    formData.append('file', imageFile)

    const res = await apiClient.post<{ corners: [number, number][] }>(
      `/api/accounts/${accountId}/receipts/detect-document-edges`,
      formData,
      { headers: { 'Content-Type': 'multipart/form-data' } },
    )

    const corners = res.data.corners
    if (corners && corners.length === 4) {
      return corners.map(([x, y]) => ({ x, y })) as [Point, Point, Point, Point]
    }
  } catch {
    // API エラー時はデフォルトを返す
  }

  return defaultCorners
}
