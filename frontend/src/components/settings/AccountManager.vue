<template>
  <div class="section">
    <div class="section-header">
      <h3 class="section-title">口座管理</h3>
      <button class="btn-add" @click="openCreate"><Plus :size="14" :stroke-width="2" /> 追加</button>
    </div>

    <!-- 口座一覧 -->
    <div class="account-list">
      <LoadingSpinner v-if="isLoading" />
      <EmptyState v-else-if="accountStore.accounts.length === 0" :icon="Landmark" message="口座が存在しません" />
      <div
        v-for="acc in accountStore.accounts"
        v-else
        :key="acc.id"
        class="account-item"
        :class="{ current: acc.id === accountStore.currentAccountId }"
      >
        <div class="account-info">
          <span class="account-name">{{ acc.name }}</span>
          <span v-if="acc.id === accountStore.currentAccountId" class="badge-current">選択中</span>
          <span class="account-balance">初期残高: {{ formatCurrency(acc.initial_balance) }}</span>
          <div class="account-users">
            <span
              v-for="u in acc.users"
              :key="u.user_id"
              class="account-user-badge"
              :class="u.role"
            >
              {{ u.username }}（{{ u.role === 'owner' ? 'オーナー' : 'メンバー' }}）
            </span>
          </div>
        </div>
        <div class="account-actions">
          <button class="btn-edit" @click="openEdit(acc)">編集</button>
          <button
            class="btn-delete"
            :disabled="accountStore.accounts.length <= 1"
            @click="handleDelete(acc.id, acc.name)"
          >
            削除
          </button>
        </div>
      </div>
    </div>

    <!-- 口座追加・編集フォーム -->
    <div v-if="showForm" class="form-wrap">
      <form class="add-form" @submit.prevent="handleSubmit">
        <div class="form-group">
          <label class="form-label">口座名</label>
          <input
            v-model="form.name"
            type="text"
            class="form-input"
            placeholder="例: メイン口座"
            required
            maxlength="100"
          />
        </div>
        <div class="form-group">
          <label class="form-label">初期残高（円）</label>
          <input
            v-model.number="form.initial_balance"
            type="number"
            class="form-input"
            step="1"
          />
        </div>
        <div v-if="!editTarget" class="form-group">
          <label class="form-label checkbox-label">
            <input v-model="form.initialize_defaults" type="checkbox" />
            基本カテゴリ（8件）を自動作成する
          </label>
          <label class="form-label checkbox-label">
            <input v-model="form.initialize_payment_methods" type="checkbox" />
            基本支払い方法（4件）を自動作成する
          </label>
        </div>
        <div class="form-group">
          <label class="form-label">テーマカラー</label>
          <div class="color-picker-row">
            <button
              v-for="c in themeColorOptions"
              :key="c"
              type="button"
              class="color-swatch"
              :class="{ selected: form.theme_color === c }"
              :style="{ background: c }"
              @click="form.theme_color = c"
            />
            <input
              v-model="form.theme_color"
              type="color"
              class="color-input-custom"
              title="カスタムカラー"
            />
          </div>
        </div>

        <!-- ユーザー管理（管理者のみ） -->
        <template v-if="editTarget && authStore.isAdmin">
          <div class="form-group">
            <label class="form-label">ユーザー追加</label>
            <div class="user-add-row">
              <div class="user-input-wrap">
                <input
                  v-model="addUserForm.username"
                  type="text"
                  class="form-input"
                  placeholder="ユーザー名"
                  autocomplete="off"
                  @input="onUsernameInput"
                  @focus="showSuggestions = true"
                  @blur="hideSuggestionsLater"
                />
                <ul v-if="showSuggestions && filteredUsers.length > 0" class="suggestions">
                  <li
                    v-for="u in filteredUsers"
                    :key="u.id"
                    @mousedown.prevent="selectUser(u)"
                  >{{ u.username }}</li>
                </ul>
              </div>
              <select v-model="addUserForm.role" class="form-select">
                <option value="owner">オーナー</option>
                <option value="member">メンバー</option>
              </select>
              <button
                type="button"
                class="btn btn-add-user"
                :disabled="!addUserForm.user_id"
                @click="handleAddUser"
              >
                追加
              </button>
            </div>
            <p class="hint-text">
              オーナーは口座の設定（カテゴリ・支払い方法・テーマカラーなど）を管理できます。メンバーは取引の閲覧・登録のみ可能です。
            </p>
          </div>
          <div class="current-users">
            <div
              v-for="u in editTarget.users"
              :key="u.user_id"
              class="current-user-row"
            >
              <span>{{ u.username }}（{{ u.role === 'owner' ? 'オーナー' : 'メンバー' }}）</span>
              <button
                type="button"
                class="btn-remove-user"
                :disabled="u.user_id === authStore.currentUserId"
                :title="u.user_id === authStore.currentUserId ? '自分自身は削除できません' : ''"
                @click="handleRemoveUser(editTarget!.id, u.user_id, u.username)"
              >
                削除
              </button>
            </div>
          </div>
        </template>

        <p v-if="errorMsg" class="error-msg">{{ errorMsg }}</p>

        <div class="form-actions">
          <button type="button" class="btn btn-cancel" @click="closeForm">キャンセル</button>
          <button type="submit" class="btn btn-save" :disabled="isSubmitting">
            {{ isSubmitting ? '保存中...' : '保存' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { Landmark, Plus } from '@lucide/vue'
import { useAccountStore } from '@/stores/account'
import { useAuthStore } from '@/stores/auth'
import { addUserToAccount, removeUserFromAccount } from '@/api/accounts'
import { fetchUsers } from '@/api/users'
import { formatCurrency } from '@/utils/format'
import { useConfirm } from '@/stores/confirm'
import { useToast } from '@/stores/toast'
import LoadingSpinner from '@/components/common/LoadingSpinner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import type { AccountResponse, AccountUserRole, UserResponse } from '@/types'

const confirm = useConfirm()
const toast = useToast()

const accountStore = useAccountStore()
const authStore = useAuthStore()

const isLoading = ref(false)
const showForm = ref(false)
const isSubmitting = ref(false)
const errorMsg = ref('')
const editTarget = ref<AccountResponse | null>(null)

const form = reactive({
  name: '',
  initial_balance: 0,
  theme_color: '#1a56a0',
  initialize_defaults: false,
  initialize_payment_methods: false,
})

const themeColorOptions = [
  '#1a56a0', '#0d7c66', '#7c3aed', '#c2410c', '#be185d',
  '#0369a1', '#4338ca', '#15803d', '#b45309', '#6d28d9',
]

const addUserForm = reactive({
  username: '',
  user_id: '',
  role: 'member' as AccountUserRole,
})

const allUsers = ref<UserResponse[]>([])
const showSuggestions = ref(false)

const filteredUsers = computed(() => {
  if (!addUserForm.username) return []
  const q = addUserForm.username.toLowerCase()
  const existingIds = new Set(editTarget.value?.users.map((u) => u.user_id) ?? [])
  return allUsers.value.filter(
    (u) => u.username.toLowerCase().includes(q) && !existingIds.has(u.id),
  )
})

function openCreate(): void {
  editTarget.value = null
  form.name = ''
  form.initial_balance = 0
  form.theme_color = '#1a56a0'
  form.initialize_defaults = false
  form.initialize_payment_methods = false
  errorMsg.value = ''
  showForm.value = true
}

function openEdit(acc: AccountResponse): void {
  editTarget.value = acc
  form.name = acc.name
  form.initial_balance = acc.initial_balance
  form.theme_color = acc.theme_color ?? '#1a56a0'
  addUserForm.username = ''
  addUserForm.user_id = ''
  addUserForm.role = 'member'
  errorMsg.value = ''
  showForm.value = true
  void loadUsers()
}

async function loadUsers(): Promise<void> {
  try {
    allUsers.value = await fetchUsers()
  } catch {
    // ユーザー一覧取得に失敗しても処理継続
  }
}

function onUsernameInput(): void {
  addUserForm.user_id = ''
  showSuggestions.value = true
}

function selectUser(u: UserResponse): void {
  addUserForm.username = u.username
  addUserForm.user_id = u.id
  showSuggestions.value = false
}

function hideSuggestionsLater(): void {
  setTimeout(() => { showSuggestions.value = false }, 150)
}

function closeForm(): void {
  showForm.value = false
  editTarget.value = null
}

async function handleSubmit(): Promise<void> {
  isSubmitting.value = true
  errorMsg.value = ''
  try {
    if (editTarget.value) {
      await accountStore.editAccount(editTarget.value.id, {
        name: form.name,
        initial_balance: form.initial_balance,
        theme_color: form.theme_color,
      })
    } else {
      await accountStore.addAccount({
        name: form.name,
        initial_balance: form.initial_balance,
        theme_color: form.theme_color,
        initialize_defaults: form.initialize_defaults,
        initialize_payment_methods: form.initialize_payment_methods,
      })
    }
    closeForm()
  } catch {
    errorMsg.value = '保存に失敗しました'
  } finally {
    isSubmitting.value = false
  }
}

async function handleDelete(id: string, name: string): Promise<void> {
  if (!await confirm(`「${name}」を削除しますか？\n口座内の取引・カテゴリ・支払い方法もすべて削除されます。`, { dangerous: true })) return
  try {
    await accountStore.removeAccount(id)
  } catch {
    toast('削除に失敗しました', 'error')
  }
}

async function handleAddUser(): Promise<void> {
  if (!editTarget.value || !addUserForm.user_id) return
  try {
    const updated = await addUserToAccount(editTarget.value.id, {
      user_id: addUserForm.user_id,
      role: addUserForm.role,
    })
    // editTargetのusersを更新
    const idx = accountStore.accounts.findIndex((a) => a.id === editTarget.value!.id)
    if (idx !== -1) {
      const acc = accountStore.accounts[idx]
      if (acc) {
        acc.users.push(updated)
        editTarget.value = acc
      }
    }
    addUserForm.username = ''
    addUserForm.user_id = ''
  } catch {
    errorMsg.value = 'ユーザーの追加に失敗しました'
  }
}

async function handleRemoveUser(accountId: string, userId: string, username: string): Promise<void> {
  if (!await confirm(`「${username}」をこの口座から削除しますか？`, { dangerous: true })) return
  try {
    await removeUserFromAccount(accountId, userId)
    const idx = accountStore.accounts.findIndex((a) => a.id === accountId)
    if (idx !== -1) {
      const acc = accountStore.accounts[idx]
      if (acc) {
        acc.users = acc.users.filter((u) => u.user_id !== userId)
        if (editTarget.value?.id === accountId) {
          editTarget.value = acc
        }
      }
    }
  } catch {
    toast('ユーザーの削除に失敗しました', 'error')
  }
}
</script>

<style scoped>
.section {
  background: #fff;
  border-radius: 12px;
  padding: 1.25rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.section-title {
  font-size: 1rem;
  font-weight: 700;
  margin: 0;
  color: #111827;
}

.btn-add {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  background: #1a56a0;
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.35rem 0.75rem;
  font-size: 0.875rem;
  cursor: pointer;
  font-weight: 600;
}

.btn-add:hover {
  background: #1547a0;
}

.account-list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}


.account-item {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding: 0.75rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #f9fafb;
}

.account-item.current {
  border-color: #1a56a0;
  background: #eff6ff;
}

.account-info {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.account-name {
  font-weight: 600;
  font-size: 0.9rem;
  color: #111827;
}

.badge-current {
  display: inline-block;
  background: #1a56a0;
  color: #fff;
  border-radius: 4px;
  padding: 0.1rem 0.4rem;
  font-size: 0.7rem;
  font-weight: 600;
}

.account-balance {
  font-size: 0.8rem;
  color: #6b7280;
}

.account-users {
  display: flex;
  flex-wrap: wrap;
  gap: 0.3rem;
  margin-top: 0.25rem;
}

.account-user-badge {
  background: #e5e7eb;
  border-radius: 4px;
  padding: 0.1rem 0.4rem;
  font-size: 0.7rem;
  color: #374151;
}

.account-user-badge.owner {
  background: #dbeafe;
  color: #1e40af;
}

.account-actions {
  display: flex;
  gap: 0.5rem;
  flex-shrink: 0;
}

.btn-edit,
.btn-delete {
  border: none;
  border-radius: 4px;
  padding: 0.25rem 0.6rem;
  font-size: 0.8rem;
  cursor: pointer;
}

.btn-edit {
  background: #e5e7eb;
  color: #374151;
}

.btn-edit:hover {
  background: #d1d5db;
}

.btn-delete {
  background: #fee2e2;
  color: #dc2626;
}

.btn-delete:hover:not(:disabled) {
  background: #fca5a5;
}

.btn-delete:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.form-wrap {
  border-top: 1px solid #e5e7eb;
  padding-top: 1rem;
}

.add-form {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.form-label {
  font-size: 0.875rem;
  font-weight: 600;
  color: #374151;
}

.form-input {
  border: 1px solid #d1d5db;
  border-radius: 6px;
  padding: 0.5rem 0.75rem;
  font-size: 0.9rem;
  outline: none;
}

.form-input:focus {
  border-color: #1a56a0;
  box-shadow: 0 0 0 2px rgba(26, 86, 160, 0.15);
}

.form-select {
  border: 1px solid #d1d5db;
  border-radius: 6px;
  padding: 0.5rem 0.75rem;
  font-size: 0.9rem;
  background: #fff;
}

.user-add-row {
  display: flex;
  gap: 0.5rem;
  align-items: flex-start;
}

.user-input-wrap {
  flex: 1;
  position: relative;
}

.user-input-wrap .form-input {
  width: 100%;
  box-sizing: border-box;
}

.suggestions {
  position: absolute;
  top: calc(100% + 2px);
  left: 0;
  right: 0;
  background: #fff;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
  list-style: none;
  margin: 0;
  padding: 0.25rem 0;
  z-index: 100;
  max-height: 160px;
  overflow-y: auto;
}

.suggestions li {
  padding: 0.4rem 0.75rem;
  font-size: 0.875rem;
  cursor: pointer;
  color: #111827;
}

.suggestions li:hover {
  background: #eff6ff;
  color: #1a56a0;
}

.btn-add-user {
  background: #1a56a0;
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.5rem 0.75rem;
  font-size: 0.85rem;
  cursor: pointer;
  white-space: nowrap;
}

.btn-add-user:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.current-users {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  padding: 0.5rem;
  background: #f9fafb;
  border-radius: 6px;
}

.current-user-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.85rem;
  color: #374151;
}

.btn-remove-user {
  background: none;
  border: none;
  color: #dc2626;
  font-size: 0.8rem;
  cursor: pointer;
}

.btn-remove-user:hover {
  text-decoration: underline;
}

.error-msg {
  color: #dc2626;
  font-size: 0.875rem;
  margin: 0;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
}

.btn {
  border: none;
  border-radius: 6px;
  padding: 0.5rem 1rem;
  font-size: 0.9rem;
  cursor: pointer;
  font-weight: 600;
}

.btn-cancel {
  background: #e5e7eb;
  color: #374151;
}

.btn-cancel:hover {
  background: #d1d5db;
}

.btn-save {
  background: #1a56a0;
  color: #fff;
}

.btn-save:hover:not(:disabled) {
  background: #1547a0;
}

.btn-save:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.color-picker-row {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  flex-wrap: wrap;
}

.color-swatch {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  border: 2px solid transparent;
  cursor: pointer;
  transition: border-color 0.15s, transform 0.15s;
}

.color-swatch:hover {
  transform: scale(1.15);
}

.color-swatch.selected {
  border-color: #111827;
  box-shadow: 0 0 0 2px #fff, 0 0 0 4px #111827;
}

.color-input-custom {
  width: 28px;
  height: 28px;
  border: 1px solid #d1d5db;
  border-radius: 50%;
  padding: 0;
  cursor: pointer;
  background: none;
}

.hint-text {
  font-size: 0.75rem;
  color: #6b7280;
  margin: 0.25rem 0 0.5rem;
  line-height: 1.4;
}
</style>
