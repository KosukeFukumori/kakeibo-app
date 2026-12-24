<template>
  <span
    ref="rootRef"
    class="help-tip"
    @mouseenter="onHoverStart"
    @mouseleave="onHoverEnd"
    @focusin="onHoverStart"
    @focusout="onFocusOut"
  >
    <button
      type="button"
      class="help-tip-btn"
      :aria-label="`${label}とは`"
      :aria-expanded="open"
      :aria-controls="popoverId"
      @click.stop="onClick"
    >
      <CircleHelp :size="size" :stroke-width="2" aria-hidden="true" />
    </button>
    <Transition name="help-tip">
      <span
        v-if="open"
        :id="popoverId"
        ref="popoverRef"
        class="help-tip-popover"
        :class="`align-${align}`"
        :style="{ translate: `${shiftX}px 0` }"
        role="tooltip"
      >
        <strong class="help-tip-title">{{ label }}</strong>
        <span class="help-tip-text"><slot /></span>
      </span>
    </Transition>
  </span>
</template>

<script lang="ts">
import { ref } from 'vue'

/** 現在開いている説明の ID（全 HelpTip で共有し、同時に開くのは1つだけにする） */
const activeTipId = ref<string | null>(null)

/**
 * マウスでホバーできる環境か（PC）。false ならタップで開閉する（スマホ・タブレット）。
 * 画面幅ではなく入力方式で判定し、マウスをつないだタブレットなどの切り替えにも追従する。
 */
const HOVER_QUERY = '(hover: hover) and (pointer: fine)'
const canHover = ref(false)
if (typeof window !== 'undefined' && window.matchMedia) {
  const mql = window.matchMedia(HOVER_QUERY)
  canHover.value = mql.matches
  mql.addEventListener('change', (e) => {
    canHover.value = e.matches
    activeTipId.value = null
  })
}
</script>

<script setup lang="ts">
/**
 * 用語の横に置く「？」ボタン。
 * PC（ホバーできる環境）ではマウスを乗せている間・キーボードでフォーカスしている間だけ説明を表示する。
 * スマホではタップで開閉し、外側のタップで閉じる。
 * どちらも Esc キーで閉じ、別の「？」を開くと開いていた説明は閉じる。
 */
import { computed, nextTick, onBeforeUnmount, useId, watch } from 'vue'
import { CircleHelp } from '@lucide/vue'

withDefaults(
  defineProps<{
    /** 説明対象の用語（見出しと読み上げに使う） */
    label: string
    /** 吹き出しをボタンのどちら側に揃えるか（画面端ではみ出さないよう調整する） */
    align?: 'left' | 'right'
    size?: number
  }>(),
  { align: 'left', size: 13 },
)

const rootRef = ref<HTMLElement | null>(null)
const popoverRef = ref<HTMLElement | null>(null)
/** 画面端からはみ出さないよう吹き出しを横にずらす量（px） */
const shiftX = ref(0)
/** 吹き出しと画面端との最小の余白（px） */
const VIEWPORT_MARGIN_PX = 8
const popoverId = `help-tip-${useId()}`
const open = computed(() => activeTipId.value === popoverId)

function close(): void {
  if (open.value) activeTipId.value = null
}

/** ボタンと吹き出しの隙間をマウスが通る間に閉じないよう、閉じるのを少し待つ */
const HOVER_CLOSE_DELAY_MS = 120
let hoverCloseTimer: ReturnType<typeof setTimeout> | null = null

function cancelHoverClose(): void {
  if (hoverCloseTimer !== null) {
    clearTimeout(hoverCloseTimer)
    hoverCloseTimer = null
  }
}

function onHoverStart(): void {
  if (!canHover.value) return
  cancelHoverClose()
  activeTipId.value = popoverId
}

function onHoverEnd(): void {
  if (!canHover.value) return
  cancelHoverClose()
  hoverCloseTimer = setTimeout(close, HOVER_CLOSE_DELAY_MS)
}

function onFocusOut(e: FocusEvent): void {
  // フォーカスが吹き出しの外へ移ったときだけ閉じる
  if (rootRef.value?.contains(e.relatedTarget as Node | null)) return
  onHoverEnd()
}

function onClick(): void {
  // PC ではホバーで開閉するため、クリックで閉じてしまわないようにする
  if (canHover.value) return
  activeTipId.value = open.value ? null : popoverId
}

function onDocumentClick(e: MouseEvent): void {
  if (rootRef.value && !rootRef.value.contains(e.target as Node)) close()
}

function onKeydown(e: KeyboardEvent): void {
  if (e.key === 'Escape') close()
}

/**
 * 吹き出しが画面の左右にはみ出す分だけ内側へずらす。
 * align はあくまで既定の向きで、置き場所や画面幅によってはそれだけでは収まらないため、実際の位置を測って補正する。
 */
function adjustPosition(): void {
  const el = popoverRef.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  // 現在のずらし量を除いた本来の左端から計算し直す
  const left = rect.left - shiftX.value
  const right = left + rect.width
  const viewportWidth = document.documentElement.clientWidth
  let shift = 0
  if (right > viewportWidth - VIEWPORT_MARGIN_PX) {
    shift = viewportWidth - VIEWPORT_MARGIN_PX - right
  }
  if (left + shift < VIEWPORT_MARGIN_PX) {
    shift = VIEWPORT_MARGIN_PX - left
  }
  shiftX.value = shift
}

watch(open, async (value) => {
  if (value) {
    document.addEventListener('click', onDocumentClick)
    document.addEventListener('keydown', onKeydown)
    window.addEventListener('resize', adjustPosition)
    shiftX.value = 0
    await nextTick()
    adjustPosition()
  } else {
    document.removeEventListener('click', onDocumentClick)
    document.removeEventListener('keydown', onKeydown)
    window.removeEventListener('resize', adjustPosition)
  }
})

onBeforeUnmount(() => {
  cancelHoverClose()
  close()
  document.removeEventListener('click', onDocumentClick)
  document.removeEventListener('keydown', onKeydown)
  window.removeEventListener('resize', adjustPosition)
})
</script>

<style scoped>
.help-tip {
  position: relative;
  display: inline-flex;
  vertical-align: middle;
}

.help-tip-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: none;
  border: none;
  padding: 0.15rem;
  margin: -0.15rem 0;
  color: inherit;
  opacity: 0.7;
  cursor: pointer;
  border-radius: 50%;
}

.help-tip-btn:hover,
.help-tip-btn[aria-expanded='true'] {
  opacity: 1;
}

.help-tip-popover {
  position: absolute;
  top: calc(100% + 6px);
  z-index: 50;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  width: max-content;
  max-width: min(17rem, calc(100vw - 2rem));
  padding: 0.65rem 0.8rem;
  background: #fff;
  color: #374151;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
  text-align: left;
  white-space: normal;
  font-weight: 400;
  letter-spacing: normal;
}

.help-tip-popover.align-left {
  left: -0.4rem;
}

.help-tip-popover.align-right {
  right: -0.4rem;
}

.help-tip-title {
  font-size: 0.78rem;
  font-weight: 700;
  color: #111827;
}

.help-tip-text {
  font-size: 0.75rem;
  line-height: 1.6;
}

.help-tip-enter-active,
.help-tip-leave-active {
  transition: opacity 0.12s ease, transform 0.12s ease;
}

.help-tip-enter-from,
.help-tip-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}
</style>
