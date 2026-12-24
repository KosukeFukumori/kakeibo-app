<template>
  <Teleport to="body">
    <Transition name="confirm">
      <div
        v-if="confirmStore.dialog"
        class="confirm-overlay"
        role="dialog"
        aria-modal="true"
        @click.self="confirmStore.respond(false)"
      >
        <div class="confirm-dialog">
          <p class="confirm-message">{{ confirmStore.dialog.message }}</p>
          <div class="confirm-actions" :class="{ 'confirm-actions--equal': confirmStore.dialog.options.reverseButtons }">
            <button
              class="btn-cancel"
              :style="confirmStore.dialog.options.reverseButtons ? { order: 2 } : undefined"
              @click="confirmStore.respond(false)"
            >
              {{ confirmStore.dialog.options.cancelLabel ?? 'キャンセル' }}
            </button>
            <button
              class="btn-confirm"
              :class="{ dangerous: confirmStore.dialog.options.dangerous }"
              :style="confirmStore.dialog.options.reverseButtons ? { order: 1 } : undefined"
              @click="confirmStore.respond(true)"
            >
              {{ confirmStore.dialog.options.confirmLabel ?? 'OK' }}
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useConfirmStore } from '@/stores/confirm'
import { useScrollLock } from '@/composables/useScrollLock'

const confirmStore = useConfirmStore()

// ダイアログ表示中は背景のスクロールをロックする
useScrollLock(computed(() => confirmStore.dialog !== null))
</script>

<style scoped>
.confirm-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: var(--z-confirm, 300);
  padding: 1rem;
}

.confirm-dialog {
  background: #fff;
  border-radius: 12px;
  padding: 1.5rem;
  max-width: 400px;
  width: 100%;
  box-shadow: var(--shadow-lg, 0 8px 32px rgba(0, 0, 0, 0.2));
}

.confirm-message {
  margin: 0 0 1.25rem;
  font-size: 0.95rem;
  color: var(--color-text-primary, #111827);
  line-height: 1.65;
  white-space: pre-line;
}

.confirm-actions {
  display: flex;
  gap: 0.625rem;
  justify-content: flex-end;
}

.confirm-actions--equal {
  justify-content: space-between;
}

.confirm-actions--equal .btn-cancel,
.confirm-actions--equal .btn-confirm {
  flex: 1;
}

.btn-cancel {
  padding: 0.5rem 1rem;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  background: #f9fafb;
  color: #374151;
  font-size: 0.9rem;
  font-weight: 500;
  cursor: pointer;
  transition: background var(--transition-fast, 0.15s ease);
}

.btn-cancel:hover {
  background: #f3f4f6;
}

.btn-confirm {
  padding: 0.5rem 1.25rem;
  border: none;
  border-radius: 6px;
  background: var(--theme-color, #1a56a0);
  color: #fff;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  transition: opacity var(--transition-fast, 0.15s ease);
}

.btn-confirm:hover {
  opacity: 0.88;
}

.btn-confirm.dangerous {
  background: var(--color-danger, #dc2626);
}

/* Transition アニメーション */
.confirm-enter-active,
.confirm-leave-active {
  transition: opacity 0.2s ease;
}

.confirm-enter-active .confirm-dialog,
.confirm-leave-active .confirm-dialog {
  transition: transform 0.2s ease, opacity 0.2s ease;
}

.confirm-enter-from,
.confirm-leave-to {
  opacity: 0;
}

.confirm-enter-from .confirm-dialog,
.confirm-leave-to .confirm-dialog {
  transform: scale(0.95) translateY(-8px);
  opacity: 0;
}
</style>
