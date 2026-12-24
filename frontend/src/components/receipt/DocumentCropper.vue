<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed, nextTick } from 'vue'
import { Crop, RotateCw, Scissors } from '@lucide/vue'
import type { Point } from '@/utils/perspectiveWarp'
import { warpPerspective, estimateOutputSize } from '@/utils/perspectiveWarp'
import { detectDocumentEdges } from '@/utils/detectDocument'
import { pushBackGuard } from '@/utils/backButtonGuard'

const props = defineProps<{
  imageFile: File
  accountId?: string
}>()

const emit = defineEmits<{
  (e: 'crop', file: File): void
  (e: 'cancel'): void
  (e: 'abort'): void
}>()

const canvasWrapRef = ref<HTMLDivElement>()
const canvasRef = ref<HTMLCanvasElement>()
const imageLoaded = ref(false)
const processing = ref(false)
const detecting = ref(true)

let releaseBackGuard: (() => void) | null = null

// 元画像
let sourceImage: HTMLImageElement | null = null
let displayScale = 1
let sourceObjectUrl = ''
// 初回検出結果（リセット用）
let initialCorners: [Point, Point, Point, Point] | null = null

// 4つのコーナーポイント（元画像座標系）
const corners = ref<[Point, Point, Point, Point]>([
  { x: 0, y: 0 },
  { x: 0, y: 0 },
  { x: 0, y: 0 },
  { x: 0, y: 0 },
])

// ドラッグ中のコーナーインデックス
const draggingIndex = ref<number | null>(null)

// 表示用のコーナー座標（Canvas座標系）
const displayCorners = computed(() => {
  return corners.value.map(p => ({
    x: p.x * displayScale,
    y: p.y * displayScale,
  }))
})

onMounted(async () => {
  // スマホの「戻る」はスキップ（=元画像のまま続行）ではなく、レシート添付そのものを中断する
  releaseBackGuard = pushBackGuard(() => emit('abort'))

  const img = new Image()

  img.onload = async () => {
    sourceImage = img
    // レイアウト確定を待ってからキャンバスを初期化
    await nextTick()
    await new Promise(r => requestAnimationFrame(r))
    initCanvas()
    // サーバー側でエッジ検出
    corners.value = await detectDocumentEdges(props.imageFile, img.naturalWidth, img.naturalHeight, props.accountId)
    initialCorners = corners.value.map(p => ({ ...p })) as [Point, Point, Point, Point]
    detecting.value = false
    imageLoaded.value = true
    drawOverlay()
  }
  img.onerror = () => {
    URL.revokeObjectURL(sourceObjectUrl)
    emit('cancel')
  }
  sourceObjectUrl = URL.createObjectURL(props.imageFile)
  img.src = sourceObjectUrl
})

onUnmounted(() => {
  releaseBackGuard?.()

  if (sourceObjectUrl) {
    URL.revokeObjectURL(sourceObjectUrl)
  }
  sourceImage = null
})

function initCanvas() {
  if (!sourceImage || !canvasRef.value || !canvasWrapRef.value) return

  const containerWidth = canvasWrapRef.value.clientWidth
  const containerHeight = canvasWrapRef.value.clientHeight

  // サイズが取得できない場合はウィンドウサイズからフォールバック
  const effectiveWidth = containerWidth || window.innerWidth - 16
  const effectiveHeight = containerHeight || window.innerHeight - 120

  const imgW = sourceImage.naturalWidth
  const imgH = sourceImage.naturalHeight

  displayScale = Math.min(
    effectiveWidth / imgW,
    effectiveHeight / imgH,
    1,
  )

  const cw = Math.round(imgW * displayScale)
  const ch = Math.round(imgH * displayScale)

  // 高DPI対応: canvasの内部解像度を devicePixelRatio 倍にする
  const dpr = window.devicePixelRatio || 1
  canvasRef.value.width = Math.round(cw * dpr)
  canvasRef.value.height = Math.round(ch * dpr)
  canvasRef.value.style.width = `${cw}px`
  canvasRef.value.style.height = `${ch}px`
}

function drawOverlay() {
  const canvas = canvasRef.value
  if (!canvas || !sourceImage) return
  const ctx = canvas.getContext('2d')!
  const dpr = window.devicePixelRatio || 1

  // 高DPI対応: スケーリング
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

  const cssW = canvas.width / dpr
  const cssH = canvas.height / dpr

  // 背景画像を描画
  ctx.clearRect(0, 0, cssW, cssH)
  ctx.drawImage(sourceImage, 0, 0, cssW, cssH)

  // 選択範囲外を暗くする（選択範囲内は元画像のまま明るく表示）
  const dc = displayCorners.value as [Point, Point, Point, Point]
  ctx.save()
  ctx.beginPath()
  // 外側の矩形（Canvas全体）
  ctx.rect(0, 0, cssW, cssH)
  // 内側の選択範囲（反時計回りで穴を開ける）
  ctx.moveTo(dc[0].x, dc[0].y)
  ctx.lineTo(dc[3].x, dc[3].y)
  ctx.lineTo(dc[2].x, dc[2].y)
  ctx.lineTo(dc[1].x, dc[1].y)
  ctx.closePath()
  ctx.fillStyle = 'rgba(0, 0, 0, 0.5)'
  ctx.fill('evenodd')
  ctx.restore()

  // 選択範囲の枠線
  ctx.strokeStyle = '#4CAF50'
  ctx.lineWidth = 2
  ctx.beginPath()
  ctx.moveTo(dc[0].x, dc[0].y)
  ctx.lineTo(dc[1].x, dc[1].y)
  ctx.lineTo(dc[2].x, dc[2].y)
  ctx.lineTo(dc[3].x, dc[3].y)
  ctx.closePath()
  ctx.stroke()

  // コーナーハンドル
  const handleRadius = 12
  const labels = ['TL', 'TR', 'BR', 'BL'] as const
  dc.forEach((p, i) => {
    ctx.beginPath()
    ctx.arc(p.x, p.y, handleRadius, 0, Math.PI * 2)
    ctx.fillStyle = draggingIndex.value === i ? '#FF9800' : '#4CAF50'
    ctx.fill()
    ctx.strokeStyle = '#fff'
    ctx.lineWidth = 2
    ctx.stroke()

    // ラベル
    ctx.fillStyle = '#fff'
    ctx.font = '10px sans-serif'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText(labels[i] ?? '', p.x, p.y)
  })

  // ルーペ: ドラッグ中のコーナー近傍を拡大表示
  if (draggingIndex.value !== null && sourceImage) {
    const dragPt = dc[draggingIndex.value]!
    const imgPt = corners.value[draggingIndex.value]!
    const loupeRadius = 50
    const loupeZoom = 3
    // ルーペ位置: ドラッグ中のポイントの上方に表示（画面外なら下方）
    const loupeY = dragPt.y - loupeRadius - 60 > 0
      ? dragPt.y - loupeRadius - 60
      : dragPt.y + loupeRadius + 60
    const loupeX = Math.max(loupeRadius + 4, Math.min(cssW - loupeRadius - 4, dragPt.x))

    ctx.save()
    // 円形クリッピング
    ctx.beginPath()
    ctx.arc(loupeX, loupeY, loupeRadius, 0, Math.PI * 2)
    ctx.clip()

    // 元画像のポイント周辺を拡大描画
    const srcSize = loupeRadius / (displayScale * loupeZoom)
    ctx.drawImage(
      sourceImage,
      imgPt.x - srcSize,
      imgPt.y - srcSize,
      srcSize * 2,
      srcSize * 2,
      loupeX - loupeRadius,
      loupeY - loupeRadius,
      loupeRadius * 2,
      loupeRadius * 2,
    )

    // 十字カーソル
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.8)'
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.moveTo(loupeX - 10, loupeY)
    ctx.lineTo(loupeX + 10, loupeY)
    ctx.moveTo(loupeX, loupeY - 10)
    ctx.lineTo(loupeX, loupeY + 10)
    ctx.stroke()

    ctx.restore()

    // ルーペの枠
    ctx.beginPath()
    ctx.arc(loupeX, loupeY, loupeRadius, 0, Math.PI * 2)
    ctx.strokeStyle = '#fff'
    ctx.lineWidth = 2
    ctx.stroke()
  }
}

// タッチ/マウスイベント
function getEventPos(e: MouseEvent | TouchEvent): Point {
  const canvas = canvasRef.value!
  const rect = canvas.getBoundingClientRect()
  if ('touches' in e) {
    const touch = e.touches[0] ?? (e as TouchEvent).changedTouches[0]
    return { x: touch!.clientX - rect.left, y: touch!.clientY - rect.top }
  }
  return { x: (e as MouseEvent).clientX - rect.left, y: (e as MouseEvent).clientY - rect.top }
}

function findNearestCorner(pos: Point): number | null {
  const dc = displayCorners.value
  const threshold = 30 // タッチしやすいように大きめ
  let minDist = threshold
  let idx: number | null = null

  dc.forEach((p, i) => {
    const dist = Math.hypot(p.x - pos.x, p.y - pos.y)
    if (dist < minDist) {
      minDist = dist
      idx = i
    }
  })
  return idx
}

function handlePointerDown(e: MouseEvent | TouchEvent) {
  e.preventDefault()
  const pos = getEventPos(e)
  const idx = findNearestCorner(pos)
  if (idx !== null) {
    draggingIndex.value = idx
    drawOverlay()
  }
}

function handlePointerMove(e: MouseEvent | TouchEvent) {
  if (draggingIndex.value === null) return
  e.preventDefault()
  const pos = getEventPos(e)

  // Canvas座標系 → 元画像座標系に変換
  const imgX = Math.max(0, Math.min(sourceImage!.naturalWidth, pos.x / displayScale))
  const imgY = Math.max(0, Math.min(sourceImage!.naturalHeight, pos.y / displayScale))

  corners.value[draggingIndex.value] = { x: Math.round(imgX), y: Math.round(imgY) }
  drawOverlay()
}

function handlePointerUp() {
  draggingIndex.value = null
  drawOverlay()
}

// 適用: 透視変換して切り出し
async function applyCrop() {
  if (!sourceImage || processing.value) return
  processing.value = true

  try {
    const { width, height } = estimateOutputSize(corners.value)
    // 最大1600pxに制限
    const maxDim = 1600
    const outScale = Math.min(1, maxDim / Math.max(width, height))
    const outW = Math.round(width * outScale)
    const outH = Math.round(height * outScale)

    const blob = await warpPerspective(sourceImage, corners.value, outW, outH)
    const baseName = props.imageFile.name.replace(/\.[^.]+$/, '')
    const file = new File([blob], `${baseName}_cropped.jpg`, {
      type: 'image/jpeg',
      lastModified: Date.now(),
    })
    emit('crop', file)
  } catch {
    // エラー時はそのまま元画像を使用
    emit('cancel')
  } finally {
    processing.value = false
  }
}

function resetCorners() {
  if (!initialCorners) return
  corners.value = initialCorners.map(p => ({ ...p })) as [Point, Point, Point, Point]
  drawOverlay()
}
</script>

<template>
  <div class="document-cropper">
    <div class="cropper-header">
      <span class="cropper-title"><Crop :size="16" :stroke-width="1.75" /> レシート切り出し</span>
      <span class="cropper-hint">四隅をドラッグして調整</span>
    </div>

    <div class="cropper-canvas-wrap" ref="canvasWrapRef">
      <canvas
        ref="canvasRef"
        @mousedown="handlePointerDown"
        @mousemove="handlePointerMove"
        @mouseup="handlePointerUp"
        @mouseleave="handlePointerUp"
        @touchstart="handlePointerDown"
        @touchmove="handlePointerMove"
        @touchend="handlePointerUp"
        @touchcancel="handlePointerUp"
      />
      <div v-if="detecting" class="cropper-loading">エッジ検出中...</div>
      <div v-else-if="!imageLoaded" class="cropper-loading">読み込み中...</div>
    </div>

    <div class="cropper-actions">
      <button type="button" class="btn-cropper btn-cropper--reset" @click="resetCorners" :disabled="processing">
        <RotateCw :size="16" :stroke-width="1.75" /> リセット
      </button>
      <button type="button" class="btn-cropper btn-cropper--cancel" @click="$emit('cancel')" :disabled="processing">
        スキップ
      </button>
      <button type="button" class="btn-cropper btn-cropper--apply" @click="applyCrop" :disabled="processing">
        <template v-if="processing">処理中...</template>
        <template v-else><Scissors :size="16" :stroke-width="1.75" /> 切り出し</template>
      </button>
    </div>
  </div>
</template>

<style scoped>
.document-cropper {
  position: fixed;
  inset: 0;
  z-index: 9999;
  background: #1a1a1a;
  display: flex;
  flex-direction: column;
  padding: 8px;
}

.cropper-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 4px;
  color: #fff;
}

.cropper-title {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  font-weight: bold;
  font-size: 1rem;
}

.cropper-hint {
  font-size: 0.8rem;
  color: #aaa;
}

.cropper-canvas-wrap {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  position: relative;
}

.cropper-canvas-wrap canvas {
  touch-action: none;
  cursor: crosshair;
}

.cropper-loading {
  position: absolute;
  color: #fff;
  font-size: 1rem;
}

.cropper-actions {
  display: flex;
  gap: 8px;
  padding: 8px 0;
}

.btn-cropper {
  flex: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.3rem;
  padding: 12px 8px;
  border: none;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: bold;
  cursor: pointer;
  transition: opacity 0.2s;
}

.btn-cropper:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn-cropper--reset {
  background: #424242;
  color: #fff;
  flex: 0.8;
}

.btn-cropper--cancel {
  background: #616161;
  color: #fff;
  flex: 0.8;
}

.btn-cropper--apply {
  background: #4CAF50;
  color: #fff;
  flex: 1.2;
}

.btn-cropper:active:not(:disabled) {
  opacity: 0.7;
}
</style>
