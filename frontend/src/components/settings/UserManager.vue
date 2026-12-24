<template>
  <div class="section">
    <div class="section-header">
      <h3 class="section-title">ユーザー管理</h3>
      <button v-if="subTab === 'list'" class="btn-add" @click="showForm = true"><Plus :size="14" :stroke-width="2" /> 追加</button>
    </div>

    <!-- サブタブ（LDAP が有効なときだけ LDAP を出す） -->
    <div v-if="ldap?.enabled" class="sub-tabs">
      <button class="sub-tab" :class="{ active: subTab === 'list' }" @click="subTab = 'list'">ユーザー一覧</button>
      <button class="sub-tab" :class="{ active: subTab === 'ldap' }" @click="subTab = 'ldap'">LDAP</button>
    </div>

    <LdapPanel v-if="subTab === 'ldap' && ldap?.enabled" :data="ldap" @saved="handleLdapSaved" />

    <!-- ユーザー一覧 -->
    <div v-show="subTab === 'list'" class="user-list">
      <LoadingSpinner v-if="isLoading" />
      <EmptyState v-else-if="users.length === 0" :icon="User" message="ユーザーが存在しません" />
      <div v-for="user in users" v-else :key="user.id" class="user-item">
        <div class="user-info">
          <span class="user-name">{{ user.username }}</span>
          <span v-if="user.is_admin" class="badge-admin">管理者</span>
          <span v-if="user.auth === 'ldap'" class="badge-ldap">LDAP</span>
        </div>
        <div v-if="user.id !== currentUserId || user.auth === 'ldap'" class="user-actions">
          <button v-if="user.auth === 'ldap'" class="btn-revert" @click="revertTarget = user">ローカルに戻す</button>
          <button
            v-if="user.id !== currentUserId"
            class="btn-toggle-admin"
            :class="{ 'is-admin': user.is_admin }"
            :disabled="togglingUserId === user.id"
            @click="handleToggleAdmin(user)"
          >
            {{ user.is_admin ? '管理者権限を外す' : '管理者に昇格' }}
          </button>
          <button v-if="user.id !== currentUserId" class="btn-delete" @click="handleDelete(user)">削除</button>
        </div>
      </div>
    </div>

    <RevertToLocalModal
      v-if="revertTarget"
      :user="revertTarget"
      @close="revertTarget = null"
      @reverted="handleReverted"
    />

    <!-- ユーザー追加フォーム -->
    <div v-if="showForm && subTab === 'list'" class="form-wrap">
      <form class="add-form" @submit.prevent="handleCreate">
        <div class="form-group">
          <label class="form-label">ユーザー名</label>
          <input
            v-model="newUser.username"
            type="text"
            class="form-input"
            placeholder="ユーザー名"
            required
            maxlength="50"
          />
        </div>
        <div class="form-group">
          <label class="form-label">パスワード（8文字以上）</label>
          <input
            v-model="newUser.password"
            type="password"
            class="form-input"
            placeholder="パスワード"
            required
            minlength="8"
          />
        </div>
        <div class="form-group form-group-inline">
          <label class="form-label">管理者権限</label>
          <input v-model="newUser.is_admin" type="checkbox" class="form-checkbox" />
        </div>
        <p class="hint-text">ONにすると、ユーザー管理や口座の作成・削除など、システム全体の設定を操作できるようになります。</p>

        <p v-if="errorMessage" class="error-msg">{{ errorMessage }}</p>

        <div class="form-actions">
          <button type="button" class="btn btn-cancel" @click="resetForm">キャンセル</button>
          <button type="submit" class="btn btn-save" :disabled="isCreating">
            {{ isCreating ? '作成中...' : '作成' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { Plus, User } from '@lucide/vue'
import { createUser, deleteUser, fetchLdapUsers, fetchUsers, updateUser } from '@/api/users'
import { useAuthStore } from '@/stores/auth'
import { useConfirm } from '@/stores/confirm'
import { useToast } from '@/stores/toast'
import LoadingSpinner from '@/components/common/LoadingSpinner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import LdapPanel from '@/components/settings/LdapPanel.vue'
import RevertToLocalModal from '@/components/settings/RevertToLocalModal.vue'
import type { LdapUsersResponse, UserResponse } from '@/types'

const confirm = useConfirm()
const toast = useToast()

const authStore = useAuthStore()

const users = ref<UserResponse[]>([])
const isLoading = ref(false)
const showForm = ref(false)
const isCreating = ref(false)
const errorMessage = ref('')
const togglingUserId = ref<string | null>(null)

const currentUserId = ref('')

// LDAP の許可の状態（取得に失敗したときは null。LDAP が無効なら enabled=false）
const ldap = ref<LdapUsersResponse | null>(null)
const subTab = ref<'list' | 'ldap'>('list')
const revertTarget = ref<UserResponse | null>(null)

const newUser = reactive({
  username: '',
  password: '',
  is_admin: false,
})

async function loadUsers(): Promise<void> {
  isLoading.value = true
  try {
    users.value = await fetchUsers()
  } finally {
    isLoading.value = false
  }
}

/** サーバーのエラーメッセージ（400 / 409 など）があればそれを使う */
function errorDetail(e: unknown, fallback: string): string {
  const err = e as { response?: { data?: { detail?: string } } }
  return err.response?.data?.detail ?? fallback
}

async function loadLdap(): Promise<void> {
  try {
    ldap.value = await fetchLdapUsers()
  } catch {
    ldap.value = null
  }
}

async function handleLdapSaved(data: LdapUsersResponse): Promise<void> {
  ldap.value = data
  await loadUsers()
  toast('LDAP のユーザーを保存しました', 'success')
}

async function handleReverted(): Promise<void> {
  revertTarget.value = null
  await Promise.all([loadUsers(), loadLdap()])
  toast('ローカルのユーザーに戻しました', 'success')
}

async function handleCreate(): Promise<void> {
  isCreating.value = true
  errorMessage.value = ''
  try {
    await createUser({ ...newUser })
    await loadUsers()
    resetForm()
  } catch (e: unknown) {
    const err = e as { response?: { data?: { detail?: string } } }
    errorMessage.value = err.response?.data?.detail ?? 'ユーザーの作成に失敗しました'
  } finally {
    isCreating.value = false
  }
}

async function handleToggleAdmin(user: UserResponse): Promise<void> {
  const action = user.is_admin ? '管理者権限を外しますか？' : '管理者に昇格しますか？'
  if (!await confirm(`「${user.username}」を${action}`)) return
  togglingUserId.value = user.id
  try {
    await updateUser(user.id, { is_admin: !user.is_admin })
    await loadUsers()
  } catch (e: unknown) {
    toast(errorDetail(e, '権限の変更に失敗しました'), 'error')
  } finally {
    togglingUserId.value = null
  }
}

async function handleDelete(user: UserResponse): Promise<void> {
  if (!await confirm(`「${user.username}」を削除しますか？`, { dangerous: true })) return
  try {
    await deleteUser(user.id)
    await loadUsers()
  } catch (e: unknown) {
    toast(errorDetail(e, '削除に失敗しました'), 'error')
  }
}

function resetForm(): void {
  showForm.value = false
  newUser.username = ''
  newUser.password = ''
  newUser.is_admin = false
  errorMessage.value = ''
}

onMounted(async () => {
  await authStore.fetchProfile()
  // /api/auth/me から自分のIDを取得
  const { fetchMe } = await import('@/api/users')
  const me = await fetchMe()
  currentUserId.value = me.id
  await Promise.all([loadUsers(), loadLdap()])
})
</script>

<style scoped>
.section {
  background: #fff;
  border-radius: 12px;
  padding: 1.25rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.75rem;
}

.section-title {
  font-size: 0.95rem;
  font-weight: 700;
  margin: 0;
  color: #111827;
}

.btn-add {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  background: var(--theme-color);
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.3rem 0.75rem;
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
}

.user-list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.empty-placeholder {
  font-size: 0.85rem;
  color: #9ca3af;
  text-align: center;
  padding: 1rem 0;
}

.user-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.6rem 0.75rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
}

.user-actions {
  display: flex;
  align-items: center;
  gap: 0.4rem;
}

.btn-toggle-admin {
  background: none;
  border: 1px solid #a5b4fc;
  color: #4338ca;
  border-radius: 6px;
  padding: 0.25rem 0.625rem;
  font-size: 0.75rem;
  cursor: pointer;
  transition: background 0.15s;
}

.btn-toggle-admin:hover:not(:disabled) {
  background: #eef2ff;
}

.btn-toggle-admin.is-admin {
  border-color: #fbbf24;
  color: #b45309;
}

.btn-toggle-admin.is-admin:hover:not(:disabled) {
  background: #fef3c7;
}

.btn-toggle-admin:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.user-info {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.user-name {
  font-size: 0.9rem;
  color: #111827;
  font-weight: 500;
}

.badge-admin {
  font-size: 0.7rem;
  background: #dbeafe;
  color: #1d4ed8;
  border-radius: 4px;
  padding: 0.15rem 0.4rem;
  font-weight: 600;
}

.sub-tabs {
  display: flex;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}

.sub-tab {
  background: #f3f4f6;
  border: none;
  border-radius: 6px;
  padding: 0.3rem 0.75rem;
  font-size: 0.8rem;
  font-weight: 600;
  color: #6b7280;
  cursor: pointer;
}

.sub-tab.active {
  background: var(--theme-color);
  color: #fff;
}

.badge-ldap {
  font-size: 0.7rem;
  background: #dcfce7;
  color: #15803d;
  border-radius: 4px;
  padding: 0.15rem 0.4rem;
  font-weight: 600;
}

.btn-revert {
  background: none;
  border: 1px solid #86efac;
  color: #15803d;
  border-radius: 6px;
  padding: 0.25rem 0.625rem;
  font-size: 0.75rem;
  cursor: pointer;
}

.btn-revert:hover {
  background: #f0fdf4;
}

.btn-delete {
  background: none;
  border: 1px solid #fca5a5;
  color: #dc2626;
  border-radius: 6px;
  padding: 0.25rem 0.625rem;
  font-size: 0.75rem;
  cursor: pointer;
}

.form-wrap {
  margin-top: 1rem;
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
  gap: 0.35rem;
}

.form-group-inline {
  flex-direction: row;
  align-items: center;
  gap: 0.5rem;
}

.form-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: #374151;
}

.form-input {
  border: 1px solid #d1d5db;
  border-radius: 8px;
  padding: 0.6rem 0.75rem;
  font-size: 0.95rem;
  width: 100%;
  box-sizing: border-box;
  outline: none;
}

.form-input:focus {
  border-color: var(--theme-color);
}

.form-checkbox {
  width: 1rem;
  height: 1rem;
  cursor: pointer;
}

.error-msg {
  font-size: 0.8rem;
  color: #dc2626;
  background: #fef2f2;
  border-radius: 6px;
  padding: 0.4rem 0.6rem;
  margin: 0;
}

.form-actions {
  display: flex;
  gap: 0.5rem;
  justify-content: flex-end;
}

.btn {
  border: none;
  border-radius: 8px;
  padding: 0.5rem 1rem;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-cancel {
  background: #f3f4f6;
  color: #374151;
}

.btn-save {
  background: var(--theme-color);
  color: #fff;
}

.hint-text {
  font-size: 0.75rem;
  color: #6b7280;
  margin: -0.25rem 0 0.5rem;
  line-height: 1.4;
}
</style>
