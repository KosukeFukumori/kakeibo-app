<template>
  <div class="sso-page">
    <div class="sso-card">
      <h1 class="app-title">家計簿</h1>
      <p v-if="!errorMessage" class="status">ログインしています...</p>
      <template v-else>
        <p class="error-msg">{{ errorMessage }}</p>
        <RouterLink class="btn-back" :to="{ name: 'Login' }" replace>ログイン画面に戻る</RouterLink>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const errorMessage = ref('')

onMounted(async () => {
  const { code, state, error } = route.query
  // 使い終わったコードを、アドレス欄と履歴に残さない
  window.history.replaceState(window.history.state, '', route.path)

  if (typeof code !== 'string' || typeof state !== 'string') {
    errorMessage.value = error
      ? `SSO でログインできませんでした（${error}）`
      : 'ログインの情報がありません。もう一度ログインしてください'
    return
  }
  try {
    // ログイン済みになると画面の枠ごと作り直されて（App.vue）、この処理がもう一度走ることがある。そのときはそのまま進む
    if ((await authStore.finishSso(code, state)) || authStore.isLoggedIn) {
      router.replace('/')
    } else {
      errorMessage.value = 'ログインの途中の情報がありません。もう一度ログインしてください'
    }
  } catch (e: unknown) {
    const err = e as { response?: { data?: { detail?: string } } }
    errorMessage.value =
      err.response?.data?.detail ?? 'ログインに失敗しました。サーバーが起動しているか確認してください。'
  }
})
</script>

<style scoped>
.sso-page {
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #1a56a0 0%, #1e3a8a 100%);
  padding: 1rem;
}

.sso-card {
  background: #fff;
  border-radius: 16px;
  padding: 2rem 1.5rem;
  width: 100%;
  max-width: 400px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.2);
  display: flex;
  flex-direction: column;
  gap: 1rem;
  text-align: center;
}

.app-title {
  font-size: 1.75rem;
  font-weight: 800;
  color: #1a56a0;
  margin: 0;
}

.status {
  color: #6b7280;
  margin: 0;
}

.error-msg {
  font-size: 0.875rem;
  color: #dc2626;
  background: #fef2f2;
  border-radius: 6px;
  padding: 0.5rem 0.75rem;
  margin: 0;
}

.btn-back {
  background: #1a56a0;
  color: #fff;
  border-radius: 8px;
  padding: 0.875rem;
  font-weight: 700;
  text-decoration: none;
}
</style>
