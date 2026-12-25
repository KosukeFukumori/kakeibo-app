<template>
  <div class="modal-overlay" @click.self="$emit('close')">
    <div class="modal">
      <h3 class="modal-title">ローカルのユーザーに戻す</h3>
      <p class="hint-text">
        「{{ user.username }}」は NAS のパスワードや SSO ではログインできなくなり、ここで決めたパスワードでログインするようになります。
        取引・口座の紐付け・APIキーはそのまま残ります。ログイン中の端末以外は、いったんログインが切れます。
      </p>
      <form class="form" @submit.prevent="handleSubmit">
        <div class="form-group">
          <label class="form-label">新しいパスワード（8文字以上）</label>
          <input
            v-model="password"
            type="password"
            class="form-input"
            placeholder="新しいパスワード"
            required
            minlength="8"
            autocomplete="new-password"
          />
        </div>
        <div class="form-group">
          <label class="form-label">新しいパスワード（確認）</label>
          <input
            v-model="confirmPassword"
            type="password"
            class="form-input"
            placeholder="新しいパスワード（再入力）"
            required
            minlength="8"
            autocomplete="new-password"
          />
        </div>

        <p v-if="errorMessage" class="error-msg">{{ errorMessage }}</p>

        <div class="form-actions">
          <button type="button" class="btn btn-cancel" @click="$emit('close')">キャンセル</button>
          <button type="submit" class="btn btn-save" :disabled="isSaving">
            {{ isSaving ? '変更中...' : 'ローカルに戻す' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { revertUserToLocal } from '@/api/users'
import { useScrollLock } from '@/composables/useScrollLock'
import type { UserResponse } from '@/types'

const props = defineProps<{ user: UserResponse }>()
const emit = defineEmits<{ close: []; reverted: [] }>()

// モーダル表示中は背景のスクロールをロックする
useScrollLock(ref(true))

const password = ref('')
const confirmPassword = ref('')
const isSaving = ref(false)
const errorMessage = ref('')

async function handleSubmit(): Promise<void> {
  errorMessage.value = ''
  if (password.value !== confirmPassword.value) {
    errorMessage.value = '新しいパスワードが一致しません'
    return
  }
  isSaving.value = true
  try {
    await revertUserToLocal(props.user.id, password.value)
    emit('reverted')
  } catch (e: unknown) {
    const err = e as { response?: { data?: { detail?: string } } }
    errorMessage.value = err.response?.data?.detail ?? 'ローカルのユーザーに戻せませんでした'
  } finally {
    isSaving.value = false
  }
}
</script>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
}

.modal {
  background: #fff;
  border-radius: 12px;
  padding: 1.5rem;
  width: min(400px, 90vw);
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.18);
}

.modal-title {
  font-size: 1.1rem;
  font-weight: 700;
  color: #111827;
  margin: 0 0 0.75rem;
}

.hint-text {
  font-size: 0.8rem;
  color: #6b7280;
  line-height: 1.5;
  margin: 0 0 1rem;
}

.form {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.form-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: #374151;
}

.form-input {
  border: 1px solid #d1d5db;
  border-radius: 6px;
  padding: 0.5rem 0.75rem;
  font-size: 0.9rem;
  outline: none;
  transition: border-color 0.15s;
}

.form-input:focus {
  border-color: #3b82f6;
}

.error-msg {
  font-size: 0.85rem;
  color: #ef4444;
  margin: 0;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
  margin-top: 0.25rem;
}

.btn {
  padding: 0.5rem 1rem;
  border-radius: 6px;
  font-size: 0.875rem;
  font-weight: 600;
  border: none;
  cursor: pointer;
  transition: opacity 0.15s;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-cancel {
  background: #f3f4f6;
  color: #374151;
}

.btn-cancel:hover:not(:disabled) {
  background: #e5e7eb;
}

.btn-save {
  background: #3b82f6;
  color: #fff;
}

.btn-save:hover:not(:disabled) {
  background: #2563eb;
}
</style>
