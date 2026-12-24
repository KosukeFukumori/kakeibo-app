<template>
  <Transition name="offline">
    <div v-if="!isOnline" class="offline-banner" role="status">
      <WifiOff :size="16" :stroke-width="1.75" aria-hidden="true" />
      <span>オフラインです。接続が戻るまで保存や読み込みができません。</span>
    </div>
  </Transition>
</template>

<script setup lang="ts">
/** 通信が切れたことを知らせ、復帰したらトーストで伝える */
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { WifiOff } from '@lucide/vue'
import { useToast } from '@/stores/toast'

const toast = useToast()
const isOnline = ref(navigator.onLine)

function onOnline(): void {
  isOnline.value = true
  toast('オンラインに戻りました', 'success')
}

function onOffline(): void {
  isOnline.value = false
}

onMounted(() => {
  window.addEventListener('online', onOnline)
  window.addEventListener('offline', onOffline)
})

onBeforeUnmount(() => {
  window.removeEventListener('online', onOnline)
  window.removeEventListener('offline', onOffline)
})
</script>

<style scoped>
.offline-banner {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: var(--z-toast, 400);
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  padding: 0.5rem 1rem;
  padding-top: calc(0.5rem + env(safe-area-inset-top));
  background: #374151;
  color: #fff;
  font-size: 0.8rem;
}

.offline-enter-active,
.offline-leave-active {
  transition: transform 0.2s ease;
}

.offline-enter-from,
.offline-leave-to {
  transform: translateY(-100%);
}
</style>
