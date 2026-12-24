<template>
  <div class="maintenance-settings-section">
    <h3 class="section-title">メンテナンス</h3>

    <!-- ───────── レシートサムネイル再生成 ───────── -->
    <div class="subsection">
      <h4 class="subsection-title">レシートサムネイル</h4>
      <p class="subsection-desc">
        過去にアップロードしたレシート画像のサムネイルを一括生成します。
      </p>
      <div class="action-row">
        <button
          class="save-btn"
          :disabled="regenRunning"
          @click="handleRegenThumbnails"
        >
          {{ regenRunning ? '生成中...' : 'サムネイル再生成' }}
        </button>
        <span v-if="regenRunning" class="saved-msg">
          {{ regenDone }} / {{ regenTotal }} 件完了
        </span>
        <span v-else-if="regenFinished" class="saved-msg">完了しました（{{ regenTotal }} 件）</span>
        <span v-if="regenError" class="error-msg">{{ regenError }}</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onUnmounted, ref } from 'vue'
import { getRegenerateThumbnailsStatus, startRegenerateThumbnails } from '@/api/receipts'

const regenRunning = ref(false)
const regenFinished = ref(false)
const regenDone = ref(0)
const regenTotal = ref(0)
const regenError = ref('')
let regenPollTimer: ReturnType<typeof setInterval> | null = null

onUnmounted(() => {
  if (regenPollTimer !== null) {
    clearInterval(regenPollTimer)
    regenPollTimer = null
  }
})

async function handleRegenThumbnails(): Promise<void> {
  regenError.value = ''
  regenFinished.value = false
  regenDone.value = 0
  regenTotal.value = 0
  try {
    await startRegenerateThumbnails()
    regenRunning.value = true
    regenPollTimer = setInterval(async () => {
      try {
        const s = await getRegenerateThumbnailsStatus()
        regenDone.value = s.done
        regenTotal.value = s.total
        if (s.status === 'done') {
          regenRunning.value = false
          regenFinished.value = true
          if (regenPollTimer !== null) {
            clearInterval(regenPollTimer)
            regenPollTimer = null
          }
        }
      } catch {
        // ポーリング失敗は無視
      }
    }, 1000)
  } catch {
    regenError.value = 'サムネイル再生成の開始に失敗しました'
  }
}
</script>

<style scoped>
.maintenance-settings-section {
  background: #fff;
  border-radius: 12px;
  padding: 1rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.section-title {
  font-size: 0.95rem;
  font-weight: 700;
  color: #111827;
  margin: 0 0 1rem;
}

.subsection {
  margin-bottom: 1.5rem;
  padding-bottom: 1rem;
  border-bottom: 1px solid #e5e7eb;
}

.subsection:last-child {
  border-bottom: none;
  margin-bottom: 0;
  padding-bottom: 0;
}

.subsection-title {
  font-size: 0.88rem;
  font-weight: 600;
  color: #374151;
  margin: 0 0 0.5rem;
}

.subsection-desc {
  font-size: 0.78rem;
  color: #6b7280;
  margin: 0 0 0.75rem;
}

.action-row {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  flex-wrap: wrap;
}

.save-btn {
  background: #2563eb;
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.45rem 1rem;
  font-size: 0.82rem;
  cursor: pointer;
}

.save-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.saved-msg {
  font-size: 0.78rem;
  color: #059669;
}

.error-msg {
  font-size: 0.78rem;
  color: #dc2626;
}
</style>
