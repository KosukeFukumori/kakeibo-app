<template>
  <Teleport to="body">
    <div class="modal-overlay">
      <div class="modal">
        <div class="modal-header">
          <span class="modal-icon" aria-hidden="true"><CalendarDays :size="20" :stroke-width="1.75" /></span>
          <h3 class="modal-title">今月の月次登録</h3>
          <button class="btn-close" @click="handleClose" aria-label="閉じる"><X :size="18" :stroke-width="1.75" /></button>
        </div>
        <div class="modal-body">
          <p class="modal-message">
            今月の定期取引がまだ登録されていません。<br />
            月次登録画面で一括登録できます。
          </p>
        </div>
        <div class="modal-actions">
          <button class="btn-dismiss" @click="handleDismiss">今月は表示しない</button>
          <button class="btn-go" @click="handleGo">月次登録へ →</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { CalendarDays, X } from '@lucide/vue'
import { useScrollLock } from '@/composables/useScrollLock'

const emit = defineEmits<{
  go: []
  dismiss: []
  close: []
}>()

// モーダル表示中は背景のスクロールをロックする
useScrollLock(ref(true))

function handleGo(): void {
  emit('go')
}

function handleDismiss(): void {
  emit('dismiss')
}

function handleClose(): void {
  emit('close')
}
</script>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2000;
  padding: 1rem;
}

.modal {
  background: #fff;
  border-radius: 16px;
  width: min(380px, 100%);
  box-shadow: 0 12px 40px rgba(0, 0, 0, 0.22);
  overflow: hidden;
}

.modal-header {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 1.25rem 1.5rem 0.75rem;
  position: relative;
}

.btn-close {
  position: absolute;
  right: 1rem;
  top: 50%;
  transform: translateY(-50%);
  display: inline-flex;
  align-items: center;
  background: none;
  border: none;
  line-height: 1;
  color: #9ca3af;
  cursor: pointer;
  padding: 0.1rem 0.3rem;
}

.btn-close:hover {
  color: #374151;
}

.modal-icon {
  display: inline-flex;
  align-items: center;
  color: var(--theme-color);
  line-height: 1;
}

.modal-title {
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  color: #111827;
}

.modal-body {
  padding: 0 1.5rem 1.25rem;
}

.modal-message {
  margin: 0;
  font-size: 0.9rem;
  color: #374151;
  line-height: 1.7;
}

.modal-actions {
  display: flex;
  gap: 0.75rem;
  padding: 0.75rem 1.5rem 1.25rem;
  border-top: 1px solid #f3f4f6;
}

.btn-dismiss {
  flex: 1;
  background: none;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  padding: 0.6rem 0.75rem;
  font-size: 0.85rem;
  color: #6b7280;
  cursor: pointer;
  transition: background 0.15s;
}

.btn-dismiss:hover {
  background: #f9fafb;
}

.btn-go {
  flex: 1;
  background: var(--theme-color);
  border: none;
  border-radius: 8px;
  padding: 0.6rem 0.75rem;
  font-size: 0.85rem;
  font-weight: 600;
  color: #fff;
  cursor: pointer;
  transition: background 0.15s;
}

.btn-go:hover {
  background: var(--theme-color-hover);
}
</style>
