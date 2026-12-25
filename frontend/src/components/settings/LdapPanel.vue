<template>
  <div class="ldap-panel">
    <p class="hint-text">
      NAS の LDAP サーバーのユーザーのうち、チェックを入れた人が NAS のパスワード（SSO を設定していれば SSO でも）でログインできます。
      管理者かどうか・使える口座は、このアプリで決めます。
    </p>
    <p class="server-info">接続先: {{ data.server }}</p>

    <p v-if="data.error" class="error-msg">{{ data.error }}</p>
    <p v-if="data.error" class="hint-text">つながるまで、許可済みのユーザーだけを表示します。変更はできません。</p>

    <EmptyState v-if="data.users.length === 0" :icon="User" message="LDAP のユーザーがいません" />
    <div v-else class="ldap-list">
      <label v-for="u in data.users" :key="u.name" class="ldap-item">
        <input
          type="checkbox"
          class="form-checkbox"
          :checked="selected.has(u.name)"
          :disabled="!!data.error || isSaving"
          @change="toggle(u.name)"
        />
        <span class="ldap-name">{{ u.name }}</span>
        <span v-if="u.display_name && u.display_name !== u.name" class="ldap-display">{{ u.display_name }}</span>
        <span v-if="u.local_exists && !u.allowed" class="badge-local">ローカルのユーザーあり</span>
      </label>
    </div>

    <p v-if="errorMessage" class="error-msg">{{ errorMessage }}</p>

    <div class="form-actions">
      <button class="btn btn-save" :disabled="!isDirty || !!data.error || isSaving" @click="handleSave">
        {{ isSaving ? '保存中...' : '保存' }}
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { User } from '@lucide/vue'
import { saveLdapUsers } from '@/api/users'
import { useConfirm } from '@/stores/confirm'
import EmptyState from '@/components/common/EmptyState.vue'
import type { LdapUsersResponse } from '@/types'

const props = defineProps<{ data: LdapUsersResponse }>()
const emit = defineEmits<{ saved: [data: LdapUsersResponse] }>()

const confirm = useConfirm()

const selected = ref<Set<string>>(new Set())
const isSaving = ref(false)
const errorMessage = ref('')

const allowedNames = computed(() => props.data.users.filter((u) => u.allowed).map((u) => u.name))

// サーバーの状態が変わったら、チェックをそれに合わせ直す
watch(
  () => props.data,
  () => {
    selected.value = new Set(allowedNames.value)
  },
  { immediate: true },
)

const isDirty = computed(() => {
  const current = new Set(allowedNames.value)
  return current.size !== selected.value.size || [...current].some((n) => !selected.value.has(n))
})

function toggle(name: string): void {
  const next = new Set(selected.value)
  if (next.has(name)) next.delete(name)
  else next.add(name)
  selected.value = next
}

async function handleSave(): Promise<void> {
  errorMessage.value = ''
  const added = props.data.users.filter((u) => selected.value.has(u.name) && !u.allowed)
  const removed = props.data.users.filter((u) => !selected.value.has(u.name) && u.allowed)

  const switching = added.filter((u) => u.local_exists).map((u) => u.name)
  if (switching.length > 0) {
    const ok = await confirm(
      `同名のローカルユーザー（${switching.join('、')}）は、このアプリのパスワードは使えなくなり、NAS のパスワードでログインするようになります。許可しますか？`,
      { confirmLabel: '許可する' },
    )
    if (!ok) return
  }
  if (removed.length > 0) {
    const ok = await confirm(
      `${removed.map((u) => u.name).join('、')} の許可を外すと、このアプリのユーザーが削除され、ログインできなくなります。外しますか？`,
      { dangerous: true, confirmLabel: '外す' },
    )
    if (!ok) return
  }

  isSaving.value = true
  try {
    emit('saved', await saveLdapUsers([...selected.value]))
  } catch (e: unknown) {
    // 400 / 409 / 503 の detail をそのまま出す
    const err = e as { response?: { data?: { detail?: string } } }
    errorMessage.value = err.response?.data?.detail ?? '保存に失敗しました'
  } finally {
    isSaving.value = false
  }
}
</script>

<style scoped>
.ldap-panel {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.hint-text {
  font-size: 0.75rem;
  color: #6b7280;
  margin: 0;
  line-height: 1.4;
}

.server-info {
  font-size: 0.8rem;
  color: #374151;
  margin: 0;
}

.ldap-list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.ldap-item {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.6rem 0.75rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  cursor: pointer;
}

.form-checkbox {
  width: 1rem;
  height: 1rem;
  cursor: pointer;
}

.ldap-name {
  font-size: 0.9rem;
  color: #111827;
  font-weight: 500;
}

.ldap-display {
  font-size: 0.8rem;
  color: #6b7280;
}

.badge-local {
  font-size: 0.7rem;
  background: #fef3c7;
  color: #b45309;
  border-radius: 4px;
  padding: 0.15rem 0.4rem;
  font-weight: 600;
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

.btn-save {
  background: var(--theme-color);
  color: #fff;
}
</style>
