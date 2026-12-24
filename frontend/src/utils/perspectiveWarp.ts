/**
 * 4点の透視変換（パースペクティブワープ）をCanvas上で実行する。
 * srcPoints: 元画像上の4隅 [topLeft, topRight, bottomRight, bottomLeft]
 * outputWidth/outputHeight: 出力画像のサイズ
 */
export interface Point {
  x: number
  y: number
}

/**
 * 4点から矩形への透視変換を行い、Blob を返す。
 * ピクセル単位の逆マッピングで高品質な変換を実現する（メッシュアーティファクトなし）。
 */
export function warpPerspective(
  sourceImage: HTMLImageElement | HTMLCanvasElement,
  srcPoints: [Point, Point, Point, Point],
  outputWidth: number,
  outputHeight: number,
  quality = 0.85,
): Promise<Blob> {
  return new Promise((resolve, reject) => {
    // 元画像のピクセルデータを取得
    const srcW = sourceImage instanceof HTMLImageElement ? sourceImage.naturalWidth : sourceImage.width
    const srcH = sourceImage instanceof HTMLImageElement ? sourceImage.naturalHeight : sourceImage.height

    const srcCanvas = document.createElement('canvas')
    srcCanvas.width = srcW
    srcCanvas.height = srcH
    const srcCtx = srcCanvas.getContext('2d')
    if (!srcCtx) {
      reject(new Error('Canvas context の取得に失敗'))
      return
    }
    srcCtx.drawImage(sourceImage, 0, 0)
    const srcData = srcCtx.getImageData(0, 0, srcW, srcH).data

    // 出力用 ImageData
    const outCanvas = document.createElement('canvas')
    outCanvas.width = outputWidth
    outCanvas.height = outputHeight
    const outCtx = outCanvas.getContext('2d')
    if (!outCtx) {
      reject(new Error('Canvas context の取得に失敗'))
      return
    }
    const outImageData = outCtx.createImageData(outputWidth, outputHeight)
    const outData = outImageData.data

    const [tl, tr, br, bl] = srcPoints

    // 出力の各ピクセルに対して、元画像上の対応座標をバイリニア補間で求める
    for (let oy = 0; oy < outputHeight; oy++) {
      const v = oy / (outputHeight - 1 || 1)
      for (let ox = 0; ox < outputWidth; ox++) {
        const u = ox / (outputWidth - 1 || 1)

        // バイリニア補間で元画像上の座標を計算
        const srcX = bilinearVal(tl.x, tr.x, br.x, bl.x, u, v)
        const srcY = bilinearVal(tl.y, tr.y, br.y, bl.y, u, v)

        // バイリニアサンプリング
        const outIdx = (oy * outputWidth + ox) * 4
        sampleBilinear(srcData, srcW, srcH, srcX, srcY, outData, outIdx)
      }
    }

    outCtx.putImageData(outImageData, 0, 0)

    outCanvas.toBlob(
      (blob) => {
        if (!blob) {
          reject(new Error('画像の生成に失敗'))
          return
        }
        resolve(blob)
      },
      'image/jpeg',
      quality,
    )
  })
}

/** 4点のバイリニア補間（スカラー値） */
function bilinearVal(
  tl: number, tr: number, br: number, bl: number,
  u: number, v: number,
): number {
  const top = tl + (tr - tl) * u
  const bottom = bl + (br - bl) * u
  return top + (bottom - top) * v
}

/** 元画像からバイリニア補間でピクセルをサンプリング */
function sampleBilinear(
  srcData: Uint8ClampedArray,
  srcW: number, srcH: number,
  sx: number, sy: number,
  outData: Uint8ClampedArray,
  outIdx: number,
): void {
  // 範囲外チェック
  if (sx < 0 || sy < 0 || sx >= srcW - 1 || sy >= srcH - 1) {
    // 最近傍でクランプ
    const cx = Math.max(0, Math.min(srcW - 1, Math.round(sx)))
    const cy = Math.max(0, Math.min(srcH - 1, Math.round(sy)))
    const idx = (cy * srcW + cx) * 4
    outData[outIdx] = srcData[idx] ?? 0
    outData[outIdx + 1] = srcData[idx + 1] ?? 0
    outData[outIdx + 2] = srcData[idx + 2] ?? 0
    outData[outIdx + 3] = 255
    return
  }

  const x0 = Math.floor(sx)
  const y0 = Math.floor(sy)
  const x1 = x0 + 1
  const y1 = y0 + 1
  const fx = sx - x0
  const fy = sy - y0

  const i00 = (y0 * srcW + x0) * 4
  const i10 = (y0 * srcW + x1) * 4
  const i01 = (y1 * srcW + x0) * 4
  const i11 = (y1 * srcW + x1) * 4

  for (let c = 0; c < 3; c++) {
    const v00 = srcData[i00 + c] ?? 0
    const v10 = srcData[i10 + c] ?? 0
    const v01 = srcData[i01 + c] ?? 0
    const v11 = srcData[i11 + c] ?? 0

    const top = v00 + (v10 - v00) * fx
    const bottom = v01 + (v11 - v01) * fx
    outData[outIdx + c] = Math.round(top + (bottom - top) * fy)
  }
  outData[outIdx + 3] = 255
}

/**
 * 出力サイズを4点の幅・高さから自動推定する
 */
export function estimateOutputSize(points: [Point, Point, Point, Point]): { width: number; height: number } {
  const [tl, tr, br, bl] = points
  const topWidth = Math.hypot(tr.x - tl.x, tr.y - tl.y)
  const bottomWidth = Math.hypot(br.x - bl.x, br.y - bl.y)
  const leftHeight = Math.hypot(bl.x - tl.x, bl.y - tl.y)
  const rightHeight = Math.hypot(br.x - tr.x, br.y - tr.y)

  const width = Math.round(Math.max(topWidth, bottomWidth))
  const height = Math.round(Math.max(leftHeight, rightHeight))
  return { width, height }
}
