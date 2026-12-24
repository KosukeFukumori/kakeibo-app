<template>
  <button
    class="id-copy-btn"
    :title="id"
    @click.stop="handleCopy"
  >
    <span class="id-label">ID</span>
    <span class="id-short">{{ id.slice(0, 8) }}…</span>
    <span v-if="copied" class="id-copied"><Check :size="12" :stroke-width="2.5" /></span>
  </button>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { Check } from '@lucide/vue'
import { useToast } from '@/stores/toast'

const props = defineProps<{ id: string }>()

const toast = useToast()
const copied = ref(false)

// navigator.clipboard はセキュアコンテキスト（HTTPS or localhost）でのみ利用可能なため、
// HTTP でアクセスしている環境向けに execCommand によるフォールバックを用意する
async function copyText(text: string): Promise<boolean> {
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text)
      return true
    } catch {
      // フォールバックへ
    }
  }
  try {
    const textarea = document.createElement('textarea')
    textarea.value = text
    textarea.style.position = 'fixed'
    textarea.style.opacity = '0'
    document.body.appendChild(textarea)
    textarea.focus()
    textarea.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(textarea)
    return ok
  } catch {
    return false
  }
}

async function handleCopy(): Promise<void> {
  const ok = await copyText(props.id)
  if (!ok) {
    toast('コピーに失敗しました', 'error')
    return
  }
  copied.value = true
  toast('IDをコピーしました', 'success')
  setTimeout(() => { copied.value = false }, 1500)
}
</script>

<style scoped>
.id-copy-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  background: none;
  border: 1px solid #e5e7eb;
  border-radius: 4px;
  padding: 0.1rem 0.4rem;
  font-size: 0.68rem;
  color: #9ca3af;
  cursor: pointer;
  white-space: nowrap;
  transition: border-color 0.15s, color 0.15s, background 0.15s;
  font-family: inherit;
}

.id-copy-btn:hover {
  border-color: var(--theme-color);
  color: var(--theme-color);
  background: #f0f5ff;
}

.id-label {
  font-weight: 700;
  font-size: 0.62rem;
  letter-spacing: 0.03em;
}

.id-short {
  font-family: ui-monospace, 'Cascadia Code', monospace;
}

.id-copied {
  display: inline-flex;
  align-items: center;
  color: #059669;
}
</style>
