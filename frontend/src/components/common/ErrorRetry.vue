<template>
  <div class="error-retry" role="alert">
    <p class="error-message">
      <CircleAlert :size="16" :stroke-width="1.75" aria-hidden="true" />
      {{ message }}
    </p>
    <button type="button" class="retry-btn" :disabled="retrying" @click="$emit('retry')">
      <RefreshCw :size="14" :stroke-width="2" :class="{ spinning: retrying }" aria-hidden="true" />
      {{ retrying ? '再読み込み中...' : '再読み込み' }}
    </button>
  </div>
</template>

<script setup lang="ts">
/** 読み込み失敗時のメッセージと再試行ボタン */
import { CircleAlert, RefreshCw } from '@lucide/vue'

defineProps<{
  message: string
  retrying?: boolean
}>()

defineEmits<{
  retry: []
}>()
</script>

<style scoped>
.error-retry {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.75rem;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 12px;
  padding: 1.25rem;
  text-align: center;
}

.error-message {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  margin: 0;
  color: #b91c1c;
  font-size: 0.875rem;
}

.retry-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  background: #fff;
  border: 1px solid #fca5a5;
  border-radius: 6px;
  color: #b91c1c;
  font-size: 0.8rem;
  font-weight: 600;
  padding: 0.35rem 0.85rem;
  cursor: pointer;
}

.retry-btn:hover:not(:disabled) {
  background: #fee2e2;
}

.retry-btn:disabled {
  opacity: 0.7;
  cursor: default;
}

.spinning {
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .spinning {
    animation: none;
  }
}
</style>
