<template>
  <div class="empty-state">
    <span v-if="icon" class="empty-icon" aria-hidden="true">
      <component :is="icon" :size="32" :stroke-width="1.5" />
    </span>
    <p class="empty-message">{{ message }}</p>
    <p v-if="hint" class="empty-hint">{{ hint }}</p>
    <!-- 次に取れる行動（ボタン・リンク）。.empty-action-btn / .empty-action-btn.secondary で装飾できる -->
    <div v-if="$slots.default" class="empty-actions">
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
import type { Component } from 'vue'

defineProps<{
  message: string
  icon?: Component
  /** 状況の補足や次にできることの説明 */
  hint?: string
}>()
</script>

<style scoped>
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.5rem;
  padding: 2.5rem 1rem;
  color: var(--color-text-faint, #9ca3af);
  text-align: center;
}

.empty-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  opacity: 0.7;
}

.empty-message {
  margin: 0;
  font-size: 0.875rem;
}

.empty-hint {
  margin: 0;
  max-width: 28rem;
  font-size: 0.78rem;
  line-height: 1.6;
  color: var(--color-text-muted, #6b7280);
}

.empty-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 0.5rem;
  margin-top: 0.5rem;
}

.empty-actions :slotted(.empty-action-btn) {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  border: 1.5px solid var(--theme-color, #1a56a0);
  border-radius: 999px;
  background: var(--theme-color, #1a56a0);
  color: #fff;
  font-size: 0.8rem;
  font-weight: 600;
  padding: 0.4rem 1rem;
  text-decoration: none;
  cursor: pointer;
}

.empty-actions :slotted(.empty-action-btn:hover) {
  background: var(--theme-color-hover, #104a90);
}

.empty-actions :slotted(.empty-action-btn.secondary) {
  background: #fff;
  color: var(--theme-color, #1a56a0);
}

.empty-actions :slotted(.empty-action-btn.secondary:hover) {
  background: var(--theme-color-bg, #1a56a01a);
}
</style>
