<template>
  <Teleport to="body">
    <div class="toast-container" aria-live="polite" aria-label="通知">
      <TransitionGroup name="toast" tag="div" class="toast-list">
        <div
          v-for="toast in toastStore.toasts"
          :key="toast.id"
          class="toast"
          :class="`toast-${toast.type}`"
          :role="toast.type === 'error' ? 'alert' : 'status'"
          @mouseenter="toastStore.pause(toast.id)"
          @mouseleave="toastStore.resume(toast.id)"
          @focusin="toastStore.pause(toast.id)"
          @focusout="toastStore.resume(toast.id)"
        >
          <span class="toast-icon" aria-hidden="true">
            <component :is="toastIcon(toast.type)" :size="18" :stroke-width="2" />
          </span>
          <span class="toast-message">{{ toast.message }}</span>
          <button
            v-if="toast.action"
            class="toast-action"
            @click="toastStore.runAction(toast)"
          >{{ toast.action.label }}</button>
          <button
            class="toast-close"
            aria-label="通知を閉じる"
            @click="toastStore.dismiss(toast.id)"
          ><X :size="16" :stroke-width="1.75" /></button>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import type { Component } from 'vue'
import { Check, Info, TriangleAlert, X } from '@lucide/vue'
import { useToastStore, type ToastType } from '@/stores/toast'

const toastStore = useToastStore()

function toastIcon(type: ToastType): Component {
  const icons: Record<ToastType, Component> = {
    success: Check,
    error: X,
    warning: TriangleAlert,
    info: Info,
  }
  return icons[type]
}
</script>

<style scoped>
.toast-container {
  position: fixed;
  bottom: 5rem;
  right: 1rem;
  z-index: var(--z-toast, 400);
  pointer-events: none;
}

@media (min-width: 768px) {
  .toast-container {
    bottom: 2rem;
    right: 1.5rem;
  }
}

.toast-list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  align-items: flex-end;
}

.toast {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  box-shadow: var(--shadow-md, 0 4px 12px rgba(0, 0, 0, 0.12));
  font-size: 0.875rem;
  font-weight: 500;
  max-width: 360px;
  min-width: 200px;
  pointer-events: all;
  border: 1px solid;
}

.toast-success {
  background: var(--color-success-bg, #d1fae5);
  color: #166534;
  border-color: var(--color-success-border, #a7f3d0);
}

.toast-error {
  background: var(--color-danger-bg, #fef2f2);
  color: #991b1b;
  border-color: var(--color-danger-border, #fca5a5);
}

.toast-warning {
  background: var(--color-warning-bg, #fffbeb);
  color: #92400e;
  border-color: var(--color-warning-border, #fde68a);
}

.toast-info {
  background: var(--color-info-bg, #eff6ff);
  color: #1e40af;
  border-color: var(--color-info-border, #bfdbfe);
}

.toast-icon {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
}

.toast-message {
  flex: 1;
  line-height: 1.5;
}

.toast-action {
  flex-shrink: 0;
  background: none;
  border: 1px solid currentColor;
  border-radius: 6px;
  color: inherit;
  font-size: 0.8rem;
  font-weight: 700;
  padding: 0.2rem 0.6rem;
  cursor: pointer;
  white-space: nowrap;
}

.toast-action:hover {
  background: rgba(0, 0, 0, 0.06);
}

.toast-close {
  display: inline-flex;
  align-items: center;
  background: none;
  border: none;
  cursor: pointer;
  color: inherit;
  opacity: 0.6;
  padding: 0 0 0 0.25rem;
  line-height: 1;
  flex-shrink: 0;
}

.toast-close:hover {
  opacity: 1;
}

/* TransitionGroup アニメーション */
.toast-enter-active,
.toast-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateX(16px);
}

.toast-move {
  transition: transform 0.2s ease;
}
</style>
