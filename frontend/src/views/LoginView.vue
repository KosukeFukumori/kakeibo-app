<template>
  <div class="login-page">
    <div class="login-card">
      <h1 class="app-title">家計簿</h1>

      <!-- セットアップフォーム（初回） -->
      <form v-if="isSetupMode" class="form" @submit.prevent="handleSetup">
        <h2 class="form-title">初回セットアップ</h2>
        <p class="form-desc">管理者アカウントを設定します</p>

        <div class="form-group">
          <label class="form-label" for="setup-username">ユーザー名 <span class="required">*</span></label>
          <input
            id="setup-username"
            v-model="setupForm.username"
            name="username"
            type="text"
            class="form-input"
            placeholder="ユーザー名"
            required
            autocomplete="username"
          />
        </div>
        <div class="form-group">
          <label class="form-label" for="setup-password">パスワード（8文字以上）<span class="required">*</span></label>
          <input
            id="setup-password"
            v-model="setupForm.password"
            name="new-password"
            type="password"
            class="form-input"
            placeholder="パスワード"
            required
            minlength="8"
            autocomplete="new-password"
          />
        </div>
        <p v-if="errorMessage" class="error-msg">{{ errorMessage }}</p>

        <button type="submit" class="btn-submit" :disabled="isLoading">
          {{ isLoading ? 'セットアップ中...' : 'セットアップを開始' }}
        </button>

        <button type="button" class="btn-link" @click="isSetupMode = false">
          既にアカウントをお持ちの方はこちら
        </button>
      </form>

      <!-- SSO でのログイン（設定されているとき） -->
      <div v-else-if="ssoLabel && !showPasswordForm" class="form">
        <p v-if="errorMessage" class="error-msg">{{ errorMessage }}</p>

        <button type="button" class="btn-submit" :disabled="isLoading" @click="handleSso">
          {{ isLoading ? '移動中...' : ssoLabel }}
        </button>

        <button type="button" class="btn-link" @click="switchForm(true)">
          パスワードでログイン
        </button>
      </div>

      <!-- ログインフォーム -->
      <form v-else-if="isConfigLoaded" class="form" @submit.prevent="handleLogin">
        <h2 class="form-title">ログイン</h2>

        <div class="form-group">
          <label class="form-label" for="login-username">ユーザー名</label>
          <input
            id="login-username"
            v-model="loginForm.username"
            name="username"
            type="text"
            class="form-input"
            placeholder="ユーザー名"
            required
            autocomplete="username"
          />
        </div>
        <div class="form-group">
          <label class="form-label" for="login-password">パスワード</label>
          <input
            id="login-password"
            v-model="loginForm.password"
            name="password"
            type="password"
            class="form-input"
            placeholder="パスワード"
            required
            autocomplete="current-password"
          />
        </div>

        <p v-if="errorMessage" class="error-msg">{{ errorMessage }}</p>

        <button type="submit" class="btn-submit" :disabled="isLoading">
          {{ isLoading ? 'ログイン中...' : 'ログイン' }}
        </button>

        <button v-if="ssoLabel" type="button" class="btn-link" @click="switchForm(false)">
          {{ ssoLabel }}
        </button>
        <button v-else type="button" class="btn-link" @click="isSetupMode = true">
          初回セットアップはこちら
        </button>
      </form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { fetchAuthConfig } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'

const authStore = useAuthStore()
const router = useRouter()

const isSetupMode = ref(false)
const isLoading = ref(false)
const errorMessage = ref('')
// SSO のボタンの文字。SSO を使わないときは null
const ssoLabel = ref<string | null>(null)
const showPasswordForm = ref(false)
// ログイン方法が分かるまで、パスワードの欄を一瞬だけ出さないようにする
const isConfigLoaded = ref(false)

onMounted(async () => {
  window.addEventListener('pageshow', handlePageShow)
  try {
    ssoLabel.value = (await fetchAuthConfig()).oidc_label
  } catch {
    // 取得できないときは、パスワードの欄を出す
  } finally {
    isConfigLoaded.value = true
  }
})

onBeforeUnmount(() => window.removeEventListener('pageshow', handlePageShow))

/** SSO の画面からブラウザの「戻る」で復元されたとき、ボタンが「移動中...」のまま残らないようにする */
function handlePageShow(event: PageTransitionEvent): void {
  if (event.persisted) isLoading.value = false
}

function switchForm(password: boolean): void {
  showPasswordForm.value = password
  errorMessage.value = ''
}

async function handleSso(): Promise<void> {
  isLoading.value = true
  errorMessage.value = ''
  try {
    await authStore.startSso()
    // このあと SSO の画面へ移るので、ボタンは押せないままにする
  } catch (e: unknown) {
    const err = e as { response?: { data?: { detail?: string } } }
    errorMessage.value =
      err.response?.data?.detail ?? 'ログインを始められませんでした。サーバーが起動しているか確認してください。'
    isLoading.value = false
  }
}

const loginForm = reactive({
  username: '',
  password: '',
})

const setupForm = reactive({
  username: '',
  password: '',
})

async function handleLogin(): Promise<void> {
  isLoading.value = true
  errorMessage.value = ''
  try {
    await authStore.login({
      username: loginForm.username,
      password: loginForm.password,
    })
    router.push('/')
  } catch (e: unknown) {
    const err = e as { response?: { status?: number; data?: { detail?: string } } }
    if (err.response?.status === 401) {
      errorMessage.value = 'ユーザー名またはパスワードが正しくありません'
    } else if (err.response?.status === 503 && err.response.data?.detail) {
      // LDAP サーバーにつながらないときなど、サーバーのメッセージをそのまま出す
      errorMessage.value = err.response.data.detail
    } else {
      errorMessage.value = 'ログインに失敗しました。サーバーが起動しているか確認してください。'
    }
  } finally {
    isLoading.value = false
  }
}

async function handleSetup(): Promise<void> {
  isLoading.value = true
  errorMessage.value = ''
  try {
    await authStore.setup({
      username: setupForm.username,
      password: setupForm.password,
      initial_balance: 0,
    })
    router.push('/')
  } catch (e: unknown) {
    const err = e as { response?: { status?: number; data?: { detail?: string } } }
    if (err.response?.status === 409) {
      errorMessage.value = 'セットアップは既に完了しています。ログインしてください。'
      isSetupMode.value = false
    } else {
      errorMessage.value = err.response?.data?.detail ?? 'セットアップに失敗しました'
    }
  } finally {
    isLoading.value = false
  }
}
</script>

<style scoped>
.login-page {
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #1a56a0 0%, #1e3a8a 100%);
  padding: 1rem;
}

.login-card {
  background: #fff;
  border-radius: 16px;
  padding: 2rem 1.5rem;
  width: 100%;
  max-width: 400px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.2);
}

.app-title {
  font-size: 1.75rem;
  font-weight: 800;
  color: #1a56a0;
  margin: 0 0 1.5rem;
  text-align: center;
}

.form-title {
  font-size: 1.1rem;
  font-weight: 700;
  margin: 0 0 0.25rem;
  color: #111827;
}

.form-desc {
  font-size: 0.8rem;
  color: #6b7280;
  margin: 0 0 1.25rem;
}

.form {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}

.form-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: #374151;
}

.required {
  color: #dc2626;
}

.form-input {
  border: 1px solid #d1d5db;
  border-radius: 8px;
  padding: 0.7rem 0.875rem;
  font-size: 1rem;
  width: 100%;
  box-sizing: border-box;
  outline: none;
  transition: border-color 0.2s;
}

.form-input:focus {
  border-color: #1a56a0;
}

.amount-wrap {
  position: relative;
}

.currency-symbol {
  position: absolute;
  left: 0.875rem;
  top: 50%;
  transform: translateY(-50%);
  color: #374151;
  font-size: 1rem;
  pointer-events: none;
}

.amount-input {
  padding-left: 1.875rem;
}

.error-msg {
  font-size: 0.875rem;
  color: #dc2626;
  background: #fef2f2;
  border-radius: 6px;
  padding: 0.5rem 0.75rem;
  margin: 0;
}

.btn-submit {
  background: #1a56a0;
  color: #fff;
  border: none;
  border-radius: 8px;
  padding: 0.875rem;
  font-size: 1rem;
  font-weight: 700;
  cursor: pointer;
  width: 100%;
  transition: opacity 0.2s;
  margin-top: 0.25rem;
}

.btn-submit:hover {
  opacity: 0.9;
}

.btn-submit:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-link {
  background: none;
  border: none;
  color: #1a56a0;
  font-size: 0.8rem;
  cursor: pointer;
  text-decoration: underline;
  padding: 0;
  text-align: center;
}
</style>
