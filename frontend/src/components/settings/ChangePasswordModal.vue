<template>
  <div class="modal-overlay" @click.self="$emit('close')">
    <div class="modal">
      <h3 class="modal-title">パスワード変更</h3>
      <form class="form" @submit.prevent="handleSubmit">
        <div class="form-group">
          <label class="form-label">現在のパスワード</label>
          <input
            v-model="currentPassword"
            type="password"
            class="form-input"
            placeholder="現在のパスワード"
            required
            autocomplete="current-password"
          />
        </div>
        <div class="form-group">
          <label class="form-label">新しいパスワード（8文字以上）</label>
          <input
            v-model="newPassword"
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
        <p v-if="successMessage" class="success-msg">{{ successMessage }}</p>

        <div class="form-actions">
          <button type="button" class="btn btn-cancel" @click="$emit('close')">
            キャンセル
          </button>
          <button type="submit" class="btn btn-save" :disabled="isSaving">
            {{ isSaving ? '変更中...' : '変更する' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { changePassword } from '@/api/users'
import { useScrollLock } from '@/composables/useScrollLock'

const emit = defineEmits<{ close: [] }>()

// モーダル表示中は背景のスクロールをロックする
useScrollLock(ref(true))

const currentPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const isSaving = ref(false)
const errorMessage = ref('')
const successMessage = ref('')

async function handleSubmit(): Promise<void> {
  errorMessage.value = ''
  successMessage.value = ''

  if (newPassword.value !== confirmPassword.value) {
    errorMessage.value = '新しいパスワードが一致しません'
    return
  }

  isSaving.value = true
  try {
    await changePassword(currentPassword.value, newPassword.value)
    successMessage.value = 'パスワードを変更しました'
    currentPassword.value = ''
    newPassword.value = ''
    confirmPassword.value = ''
    setTimeout(() => emit('close'), 1000)
  } catch (e: unknown) {
    const err = e as { response?: { data?: { detail?: string } } }
    errorMessage.value = err.response?.data?.detail ?? 'パスワードの変更に失敗しました'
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

.success-msg {
  font-size: 0.85rem;
  color: #22c55e;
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
