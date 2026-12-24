<template>
  <div class="section">
    <div class="section-header">
      <h3 class="section-title">APIキー管理</h3>
      <div class="header-actions">
        <a href="/docs" target="_blank" rel="noopener" class="btn-api-docs"><BookOpen :size="14" :stroke-width="1.75" /> API Docs</a>
        <button class="btn-add" @click="showForm = true"><Plus :size="14" :stroke-width="2" /> 発行</button>
      </div>
    </div>

    <p class="description">
      CLIツールなどからAPIを利用するためのキーを管理します。<br />
      キーの平文は発行時のみ表示されます。安全な場所に保管してください。
    </p>

    <!-- 使い方説明（アコーディオン） -->
    <details class="usage-details">
      <summary class="usage-summary">APIとしての使い方</summary>
      <div class="usage-body">
        <p class="usage-desc">
          APIキーは <code>Authorization</code> ヘッダーに <code>Bearer</code> スキームで指定します。<br />
          アクセストークン（ログイン認証）の代わりとして使用できます。
        </p>

        <div class="usage-section">
          <span class="usage-label">認証ヘッダー</span>
          <div class="code-block">
            <code>Authorization: Bearer kk_xxxxxxxxxxxxxxxx...</code>
          </div>
        </div>

        <div class="usage-section">
          <span class="usage-label">取引一覧の取得（curl）</span>
          <div class="code-block">
            <pre>curl -H "Authorization: Bearer ${'{YOUR_API_KEY}'}" \
     http://&lt;サーバーアドレス&gt;/api/accounts/{{ currentAccountId ?? '&lt;口座ID&gt;' }}/transactions?month=2026-03</pre>
          </div>
        </div>

        <div class="usage-section">
          <span class="usage-label">取引の登録（curl）</span>
          <div class="code-block">
            <pre>curl -X POST http://&lt;サーバーアドレス&gt;/api/accounts/{{ currentAccountId ?? '&lt;口座ID&gt;' }}/transactions \
     -H "Authorization: Bearer ${'{YOUR_API_KEY}'}" \
     -H "Content-Type: application/json" \
     -d '{
       "type": "expense",
       "amount": 1500,
       "description": "コンビニ",
       "category_id": "&lt;カテゴリID&gt;",
       "payment_method_id": "&lt;支払い方法ID&gt;",
       "transaction_date": "2026-03-05"
     }'</pre>
          </div>
        </div>
      </div>
    </details>

    <!-- MCPとしての使い方（アコーディオン） -->
    <details class="usage-details">
      <summary class="usage-summary">MCPとしての使い方</summary>
      <div class="usage-body">
        <p class="usage-desc">
          Claude Desktop・Claude Code などのMCP対応クライアントから、同じAPIキーで直接接続できます。<br />
          口座はAPIキーに紐づくため、接続時に口座を指定する必要はありません。
        </p>

        <div class="usage-section">
          <span class="usage-label">接続先エンドポイント</span>
          <div class="code-block">
            <code>http://&lt;サーバーアドレス&gt;/mcp</code>
          </div>
        </div>

        <div class="usage-section">
          <span class="usage-label">クライアント設定例（mcpServers）</span>
          <div class="code-block">
            <pre>{
  "mcpServers": {
    "kakeibo": {
      "type": "http",
      "url": "http://&lt;サーバーアドレス&gt;/mcp",
      "headers": {
        "Authorization": "Bearer ${'{YOUR_API_KEY}'}"
      }
    }
  }
}</pre>
          </div>
        </div>

        <p class="usage-note">
          利用できるツールはAPIキーのスコープに応じて自動的に絞り込まれます（例:
          <code>transactions:read</code> のみのキーでは取引の作成・更新・削除系ツールは表示されません）。<br />
          PDF明細解析・レシートのクイックスキャン・入力補完など、GUI操作専用の機能はAPIキー自体を受け付けないため、MCPツールとしても提供されません。
        </p>
      </div>
    </details>

    <!-- IDリファレンス -->
    <details class="usage-details">
      <summary class="usage-summary">IDリファレンス</summary>
      <div class="usage-body">
        <p class="usage-desc">APIリクエストで使用するIDを確認・コピーできます。</p>

        <!-- カテゴリ -->
        <div class="ref-section">
          <span class="ref-section-title">カテゴリ</span>
          <div class="ref-list">
            <div v-for="cat in masterStore.categories" :key="cat.id" class="ref-row">
              <span class="ref-name">
                <span v-if="cat.icon" aria-hidden="true">{{ cat.icon }}</span>
                {{ cat.name }}
              </span>
              <IdCopyButton :id="cat.id" />
            </div>
            <p v-if="masterStore.categories.length === 0" class="ref-empty">カテゴリがありません</p>
          </div>
        </div>

        <!-- 支払い方法 -->
        <div class="ref-section">
          <span class="ref-section-title">支払い方法</span>
          <div class="ref-list">
            <div v-for="pm in activePaymentMethods" :key="pm.id" class="ref-row">
              <span class="ref-name">{{ pm.name }}</span>
              <IdCopyButton :id="pm.id" />
            </div>
            <p v-if="activePaymentMethods.length === 0" class="ref-empty">支払い方法がありません</p>
          </div>
        </div>
      </div>
    </details>

    <!-- キー一覧 -->
    <div class="key-list">
      <LoadingSpinner v-if="isLoading" />
      <EmptyState v-else-if="keys.length === 0" :icon="KeyRound" message="APIキーがありません" />
      <div v-for="key in keys" v-else :key="key.id" class="key-item">
        <div class="key-info">
          <span class="key-name">{{ key.name }}</span>
          <div class="key-scopes">
            <span
              v-for="s in key.scopes"
              :key="s"
              class="scope-badge"
              :class="scopeBadgeClass(s)"
            >{{ scopeLabel(s) }}</span>
          </div>
          <span class="key-meta">
            発行: {{ formatDate(key.created_at) }}
            <template v-if="key.last_used_at">
              ／ 最終利用: {{ formatDate(key.last_used_at) }}
            </template>
            <template v-else>
              ／ 未使用
            </template>
          </span>
        </div>
        <div class="key-actions">
          <button class="btn-edit" @click="openEdit(key)">編集</button>
          <button class="btn-delete" @click="handleDelete(key)">削除</button>
        </div>
      </div>
    </div>

    <!-- 発行フォーム（モーダル） -->
    <div v-if="showForm" class="modal-overlay" @click.self="resetForm">
      <div class="modal-card modal-card--wide">
        <div class="modal-header">
          <h4 class="modal-title">APIキーを発行</h4>
          <button class="modal-close" aria-label="閉じる" @click="resetForm"><X :size="18" :stroke-width="1.75" /></button>
        </div>

        <form @submit.prevent="handleCreate">
          <div class="form-group">
            <label class="form-label">キー名（用途メモ） <span class="required">*</span></label>
            <input
              v-model="newName"
              type="text"
              class="form-input"
              placeholder="例: 家計簿CLIツール"
              required
              maxlength="100"
              autofocus
            />
          </div>

          <div class="form-group">
            <label class="form-label">スコープ（権限）</label>
            <div class="scopes-grid">
              <label
                v-for="opt in scopeOptions"
                :key="opt.value"
                class="scope-check"
                :class="{
                  'scope-check--disabled': selectedScopes.includes('*') && opt.value !== '*',
                  'scope-check--selected': selectedScopes.includes(opt.value),
                }"
              >
                <input
                  type="checkbox"
                  :value="opt.value"
                  :checked="selectedScopes.includes(opt.value)"
                  :disabled="selectedScopes.includes('*') && opt.value !== '*'"
                  @change="toggleScope(opt.value)"
                />
                <span class="scope-check-label">
                  <span class="scope-check-head">
                    <strong>{{ opt.label }}</strong>
                    <span class="scope-badge" :class="`scope-badge--${opt.color}`">{{ opt.value }}</span>
                  </span>
                  <span class="scope-check-desc">{{ opt.description }}</span>
                  <!-- * 以外はエンドポイント詳細を折りたたみで表示 -->
                  <details v-if="opt.value !== '*' && opt.endpoints.length > 0" class="scope-endpoints-details">
                    <summary class="scope-endpoints-summary">対象エンドポイント</summary>
                    <span class="scope-endpoints">
                      <span v-for="ep in opt.endpoints" :key="ep.method + ep.path" class="scope-ep">
                        <span class="scope-ep-method" :class="`scope-ep-method--${ep.method.toLowerCase()}`">{{ ep.method }}</span>
                        <code class="scope-ep-path">{{ ep.path }}</code>
                        <span class="scope-ep-desc">{{ ep.desc }}</span>
                      </span>
                    </span>
                  </details>
                </span>
              </label>
            </div>
            <p v-if="selectedScopes.length === 0" class="error-msg">スコープを1つ以上選択してください</p>
          </div>

          <p v-if="errorMessage" class="error-msg">{{ errorMessage }}</p>

          <div class="form-actions">
            <button type="button" class="btn btn-cancel" @click="resetForm">キャンセル</button>
            <button type="submit" class="btn btn-save" :disabled="isCreating || selectedScopes.length === 0">
              {{ isCreating ? '発行中...' : '発行' }}
            </button>
          </div>
        </form>
      </div>
    </div>

    <!-- 編集フォーム（モーダル） -->
    <div v-if="editingKey" class="modal-overlay" @click.self="resetEditForm">
      <div class="modal-card modal-card--wide">
        <div class="modal-header">
          <h4 class="modal-title">APIキーを編集</h4>
          <button class="modal-close" aria-label="閉じる" @click="resetEditForm"><X :size="18" :stroke-width="1.75" /></button>
        </div>

        <form @submit.prevent="handleUpdate">
          <div class="form-group">
            <label class="form-label">キー名（用途メモ） <span class="required">*</span></label>
            <input
              v-model="editName"
              type="text"
              class="form-input"
              required
              maxlength="100"
              autofocus
            />
          </div>

          <div class="form-group">
            <label class="form-label">スコープ（権限）</label>
            <div class="scopes-grid">
              <label
                v-for="opt in scopeOptions"
                :key="opt.value"
                class="scope-check"
                :class="{
                  'scope-check--disabled': editSelectedScopes.includes('*') && opt.value !== '*',
                  'scope-check--selected': editSelectedScopes.includes(opt.value),
                }"
              >
                <input
                  type="checkbox"
                  :value="opt.value"
                  :checked="editSelectedScopes.includes(opt.value)"
                  :disabled="editSelectedScopes.includes('*') && opt.value !== '*'"
                  @change="toggleEditScope(opt.value)"
                />
                <span class="scope-check-label">
                  <span class="scope-check-head">
                    <strong>{{ opt.label }}</strong>
                    <span class="scope-badge" :class="`scope-badge--${opt.color}`">{{ opt.value }}</span>
                  </span>
                  <span class="scope-check-desc">{{ opt.description }}</span>
                  <details v-if="opt.value !== '*' && opt.endpoints.length > 0" class="scope-endpoints-details">
                    <summary class="scope-endpoints-summary">対象エンドポイント</summary>
                    <span class="scope-endpoints">
                      <span v-for="ep in opt.endpoints" :key="ep.method + ep.path" class="scope-ep">
                        <span class="scope-ep-method" :class="`scope-ep-method--${ep.method.toLowerCase()}`">{{ ep.method }}</span>
                        <code class="scope-ep-path">{{ ep.path }}</code>
                        <span class="scope-ep-desc">{{ ep.desc }}</span>
                      </span>
                    </span>
                  </details>
                </span>
              </label>
            </div>
            <p v-if="editSelectedScopes.length === 0" class="error-msg">スコープを1つ以上選択してください</p>
          </div>

          <p v-if="editErrorMessage" class="error-msg">{{ editErrorMessage }}</p>

          <div class="form-actions">
            <button type="button" class="btn btn-cancel" @click="resetEditForm">キャンセル</button>
            <button type="submit" class="btn btn-save" :disabled="isUpdating || editSelectedScopes.length === 0">
              {{ isUpdating ? '保存中...' : '保存' }}
            </button>
          </div>
        </form>
      </div>
    </div>

    <!-- 発行直後のキー表示モーダル -->
    <div v-if="createdKey" class="modal-overlay" @click.self="createdKey = null">
      <div class="modal-card">
        <h4 class="modal-title"><KeyRound :size="16" :stroke-width="1.75" /> APIキーを発行しました</h4>
        <p class="modal-note">
          このキーは<strong>今回のみ</strong>表示されます。必ずコピーして安全な場所に保管してください。
        </p>

        <div class="key-display">
          <code class="key-text">{{ createdKey }}</code>
          <button class="btn-copy" @click="copyKey">
            <template v-if="copied">コピー済み <Check :size="14" :stroke-width="2" /></template>
            <template v-else>コピー</template>
          </button>
        </div>

        <button class="btn btn-save" style="width: 100%; margin-top: 1rem;" @click="createdKey = null">
          閉じる
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { BookOpen, Check, KeyRound, Plus, X } from '@lucide/vue'
import { createApiKey, deleteApiKey, fetchApiKeys, fetchScopes, updateApiKey } from '@/api/apiKeys'
import { useAccountStore } from '@/stores/account'
import { useMasterStore } from '@/stores/master'
import { useConfirm } from '@/stores/confirm'
import { useToast } from '@/stores/toast'
import { useScrollLock } from '@/composables/useScrollLock'
import IdCopyButton from '@/components/common/IdCopyButton.vue'
import LoadingSpinner from '@/components/common/LoadingSpinner.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import type { ApiKeyResponse, ScopeInfo } from '@/types'

const confirm = useConfirm()
const toast = useToast()

const { currentAccountId } = useAccountStore()
const masterStore = useMasterStore()

// スコープ定義はバックエンドから取得する（ハードコード不要）
const scopeOptions = ref<ScopeInfo[]>([])

function scopeLabel(s: string): string {
  return scopeOptions.value.find((o) => o.value === s)?.label ?? s
}

function scopeBadgeClass(s: string): string {
  const color = scopeOptions.value.find((o) => o.value === s)?.color ?? 'gray'
  return `scope-badge--${color}`
}

// 失効（無効化）した支払い方法はAPIリクエストに使えないため、IDリファレンスには表示しない
const activePaymentMethods = computed(() => masterStore.paymentMethods.filter((pm) => pm.is_active))

const keys = ref<ApiKeyResponse[]>([])
const isLoading = ref(false)
const showForm = ref(false)
const isCreating = ref(false)
const errorMessage = ref('')
const newName = ref('')
const selectedScopes = ref<string[]>(['*'])
const createdKey = ref<string | null>(null)
const copied = ref(false)

const editingKey = ref<ApiKeyResponse | null>(null)
const editName = ref('')
const editSelectedScopes = ref<string[]>([])
const isUpdating = ref(false)
const editErrorMessage = ref('')

// モーダル表示中は背景のスクロールをロックする
useScrollLock(computed(() => showForm.value || createdKey.value !== null || editingKey.value !== null))

async function loadKeys(): Promise<void> {
  isLoading.value = true
  try {
    keys.value = await fetchApiKeys(currentAccountId!)
  } finally {
    isLoading.value = false
  }
}

async function handleCreate(): Promise<void> {
  if (selectedScopes.value.length === 0) return
  isCreating.value = true
  errorMessage.value = ''
  try {
    const result = await createApiKey(currentAccountId!, { name: newName.value, scopes: selectedScopes.value })
    createdKey.value = result.key
    await loadKeys()
    resetForm()
  } catch (e: unknown) {
    const err = e as { response?: { data?: { detail?: string } } }
    errorMessage.value = err.response?.data?.detail ?? 'キーの発行に失敗しました'
  } finally {
    isCreating.value = false
  }
}

function openEdit(key: ApiKeyResponse): void {
  editingKey.value = key
  editName.value = key.name
  editSelectedScopes.value = [...key.scopes]
  editErrorMessage.value = ''
}

function resetEditForm(): void {
  editingKey.value = null
  editName.value = ''
  editSelectedScopes.value = []
  editErrorMessage.value = ''
}

function toggleEditScope(value: string): void {
  if (value === '*') {
    editSelectedScopes.value = editSelectedScopes.value.includes('*') ? [] : ['*']
  } else {
    const idx = editSelectedScopes.value.indexOf(value)
    if (idx >= 0) {
      editSelectedScopes.value = editSelectedScopes.value.filter((s) => s !== value)
    } else {
      editSelectedScopes.value = [...editSelectedScopes.value.filter((s) => s !== '*'), value]
    }
  }
}

async function handleUpdate(): Promise<void> {
  if (!editingKey.value || editSelectedScopes.value.length === 0) return
  isUpdating.value = true
  editErrorMessage.value = ''
  try {
    await updateApiKey(currentAccountId!, editingKey.value.id, {
      name: editName.value,
      scopes: editSelectedScopes.value,
    })
    await loadKeys()
    resetEditForm()
  } catch (e: unknown) {
    const err = e as { response?: { data?: { detail?: string } } }
    editErrorMessage.value = err.response?.data?.detail ?? '更新に失敗しました'
  } finally {
    isUpdating.value = false
  }
}

async function handleDelete(key: ApiKeyResponse): Promise<void> {
  if (!await confirm(`「${key.name}」を削除しますか？\nこのキーは使用できなくなります。`, { dangerous: true })) return
  try {
    await deleteApiKey(currentAccountId!, key.id)
    await loadKeys()
  } catch {
    toast('削除に失敗しました', 'error')
  }
}

// navigator.clipboard はセキュアコンテキスト（HTTPS or localhost）でのみ利用可能なため、
// HTTP でアクセスしている環境向けに execCommand によるフォールバックを用意する
async function copyText(text: string): Promise<boolean> {
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text)
      return true
    } catch {
      // フォールバックへ
    }
  }
  try {
    const textarea = document.createElement('textarea')
    textarea.value = text
    textarea.style.position = 'fixed'
    textarea.style.opacity = '0'
    document.body.appendChild(textarea)
    textarea.focus()
    textarea.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(textarea)
    return ok
  } catch {
    return false
  }
}

async function copyKey(): Promise<void> {
  if (!createdKey.value) return
  const ok = await copyText(createdKey.value)
  if (!ok) {
    toast('コピーに失敗しました。手動で選択してコピーしてください', 'error')
    return
  }
  copied.value = true
  setTimeout(() => { copied.value = false }, 2000)
}

function toggleScope(value: string): void {
  if (value === '*') {
    selectedScopes.value = selectedScopes.value.includes('*') ? [] : ['*']
  } else {
    const idx = selectedScopes.value.indexOf(value)
    if (idx >= 0) {
      selectedScopes.value = selectedScopes.value.filter((s) => s !== value)
    } else {
      selectedScopes.value = [...selectedScopes.value.filter((s) => s !== '*'), value]
    }
  }
}

function resetForm(): void {
  showForm.value = false
  newName.value = ''
  selectedScopes.value = ['*']
  errorMessage.value = ''
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('ja-JP', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  })
}

onMounted(async () => {
  await Promise.all([loadKeys(), fetchScopes().then((s) => { scopeOptions.value = s })])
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
  margin-bottom: 0.5rem;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.btn-api-docs {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  background: #f3f4f6;
  color: #374151;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  padding: 0.4rem 0.75rem;
  font-size: 0.8rem;
  font-weight: 600;
  text-decoration: none;
  white-space: nowrap;
}

.btn-api-docs:hover {
  background: #e5e7eb;
}

.section-title {
  font-size: 0.95rem;
  font-weight: 700;
  margin: 0;
  color: #111827;
}

.description {
  font-size: 0.8rem;
  color: #6b7280;
  margin: 0 0 0.75rem;
  line-height: 1.5;
}

.description code {
  background: #f3f4f6;
  color: #374151;
  padding: 0.1rem 0.3rem;
  border-radius: 3px;
  font-size: 0.72rem;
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

/* --- キー一覧 --- */
.key-list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.key-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.6rem 0.75rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  gap: 0.5rem;
}

.key-info {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  min-width: 0;
}

.key-name {
  font-size: 0.875rem;
  font-weight: 600;
  color: #111827;
}

.key-scopes {
  display: flex;
  flex-wrap: wrap;
  gap: 0.3rem;
  margin: 0.1rem 0;
}

.key-meta {
  font-size: 0.75rem;
  color: #9ca3af;
}

.key-actions {
  display: flex;
  gap: 0.4rem;
  flex-shrink: 0;
}

.btn-edit {
  background: none;
  border: 1px solid #d1d5db;
  color: #374151;
  border-radius: 6px;
  padding: 0.25rem 0.6rem;
  font-size: 0.78rem;
  cursor: pointer;
  white-space: nowrap;
}

.btn-delete {
  background: none;
  border: 1px solid #ef4444;
  color: #ef4444;
  border-radius: 6px;
  padding: 0.25rem 0.6rem;
  font-size: 0.78rem;
  cursor: pointer;
  white-space: nowrap;
}

/* --- スコープバッジ --- */
.scope-badge {
  font-size: 0.7rem;
  font-weight: 600;
  padding: 0.1rem 0.45rem;
  border-radius: 999px;
}

.scope-badge--danger  { background: #fee2e2; color: #b91c1c; }
.scope-badge--info    { background: #dbeafe; color: #1d4ed8; }
.scope-badge--warning { background: #fef9c3; color: #a16207; }
.scope-badge--success { background: #dcfce7; color: #15803d; }

/* --- モーダル共通 --- */
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 300;
  padding: 1rem;
  animation: overlayFadeIn 0.2s ease;
}

@keyframes overlayFadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

.modal-card {
  background: #fff;
  border-radius: 12px;
  padding: 1.5rem;
  width: 100%;
  max-width: 520px;
  max-height: 90dvh;
  overflow-y: auto;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.18);
  animation: cardScaleIn 0.2s ease;
}

@keyframes cardScaleIn {
  from { opacity: 0; transform: scale(0.96) translateY(-8px); }
  to { opacity: 1; transform: scale(1) translateY(0); }
}

@media (min-width: 720px) {
  .modal-card--wide {
    max-width: 720px;
  }
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 1rem;
}

.modal-title {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  font-size: 1rem;
  font-weight: 700;
  margin: 0;
  color: #111827;
}

.modal-close {
  display: inline-flex;
  align-items: center;
  background: none;
  border: none;
  color: #6b7280;
  cursor: pointer;
  line-height: 1;
  padding: 0.1rem 0.2rem;
}

.modal-close:hover {
  color: #111827;
}

.modal-note {
  font-size: 0.82rem;
  color: #6b7280;
  margin: 0 0 1rem;
  line-height: 1.5;
}

/* --- 発行フォーム --- */
.form-group {
  margin-bottom: 1rem;
}

.form-label {
  display: block;
  font-size: 0.8rem;
  font-weight: 600;
  color: #374151;
  margin-bottom: 0.35rem;
}

.required {
  color: #dc2626;
}

.form-input {
  width: 100%;
  box-sizing: border-box;
  padding: 0.5rem 0.7rem;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  font-size: 0.875rem;
}

.scopes-grid {
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
}

.scope-check {
  display: flex;
  align-items: flex-start;
  gap: 0.5rem;
  cursor: pointer;
  padding: 0.5rem 0.65rem;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #fafafa;
  transition: border-color 0.15s, background 0.15s;
}

.scope-check:hover {
  background: #f3f4f6;
}

.scope-check--selected {
  border-color: var(--theme-color-border, #1a56a066);
  background: var(--theme-color-bg, #1a56a01a);
}

.scope-check input[type="checkbox"] {
  margin-top: 0.15rem;
  flex-shrink: 0;
  accent-color: var(--theme-color);
}

.scope-check--disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.scope-check-label {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  min-width: 0;
  flex: 1;
}

.scope-check-head {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}

.scope-check-head strong {
  font-size: 0.85rem;
  color: #111827;
}

.scope-check-desc {
  font-size: 0.75rem;
  color: #6b7280;
}

/* エンドポイント詳細（折りたたみ） */
.scope-endpoints-details {
  margin-top: 0.35rem;
}

.scope-endpoints-summary {
  font-size: 0.72rem;
  color: #9ca3af;
  cursor: pointer;
  list-style: none;
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
}

.scope-endpoints-summary::before {
  content: '▶';
  font-size: 0.55rem;
  transition: transform 0.15s;
}

details[open] > .scope-endpoints-summary::before {
  transform: rotate(90deg);
}

.scope-endpoints {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  margin-top: 0.35rem;
  padding-top: 0.35rem;
  border-top: 1px solid #e5e7eb;
}

.scope-ep {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  flex-wrap: wrap;
}

.scope-ep-method {
  font-size: 0.62rem;
  font-weight: 700;
  padding: 0.05rem 0.35rem;
  border-radius: 3px;
  white-space: nowrap;
  min-width: 3rem;
  text-align: center;
}

.scope-ep-method--get    { background: #dbeafe; color: #1d4ed8; }
.scope-ep-method--post   { background: #dcfce7; color: #15803d; }
.scope-ep-method--put    { background: #fef9c3; color: #a16207; }
.scope-ep-method--patch  { background: #ffedd5; color: #c2410c; }
.scope-ep-method--delete { background: #fee2e2; color: #b91c1c; }

.scope-ep-path {
  font-size: 0.68rem;
  color: #374151;
  background: #f3f4f6;
  padding: 0.05rem 0.3rem;
  border-radius: 3px;
  white-space: nowrap;
}

.scope-ep-desc {
  font-size: 0.68rem;
  color: #9ca3af;
}

.error-msg {
  font-size: 0.8rem;
  color: #ef4444;
  margin: 0.25rem 0 0.5rem;
}

.form-actions {
  display: flex;
  gap: 0.5rem;
  justify-content: flex-end;
}

.btn {
  padding: 0.45rem 1rem;
  border: none;
  border-radius: 6px;
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
}

.btn-cancel {
  background: #f3f4f6;
  color: #374151;
}

.btn-save {
  background: var(--theme-color);
  color: #fff;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

/* --- 発行完了モーダル --- */
.key-display {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  background: #f3f4f6;
  border-radius: 8px;
  padding: 0.6rem 0.75rem;
}

.key-text {
  font-family: ui-monospace, 'Cascadia Code', monospace;
  font-size: 0.78rem;
  color: var(--theme-color);
  word-break: break-all;
  flex: 1;
}

.btn-copy {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  background: var(--theme-color);
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.3rem 0.65rem;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}

/* --- 使い方アコーディオン --- */
.usage-details {
  margin: 0 0 0.75rem;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  overflow: hidden;
}

.usage-summary {
  padding: 0.5rem 0.75rem;
  font-size: 0.82rem;
  font-weight: 600;
  color: #374151;
  cursor: pointer;
  background: #f9fafb;
  list-style: none;
  display: flex;
  align-items: center;
  gap: 0.35rem;
}

.usage-summary::before {
  content: '▶';
  font-size: 0.65rem;
  transition: transform 0.15s;
}

details[open] .usage-summary::before {
  transform: rotate(90deg);
}

.usage-body {
  padding: 0.75rem;
  display: flex;
  flex-direction: column;
  gap: 0.65rem;
}

.usage-desc {
  font-size: 0.8rem;
  color: #6b7280;
  line-height: 1.6;
  margin: 0;
}

.usage-section {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.usage-label {
  font-size: 0.75rem;
  font-weight: 600;
  color: #374151;
}

.code-block {
  background: #1f2937;
  border-radius: 6px;
  padding: 0.5rem 0.75rem;
  overflow-x: auto;
}

.code-block code,
.code-block pre {
  font-family: ui-monospace, 'Cascadia Code', monospace;
  font-size: 0.75rem;
  color: #d1fae5;
  margin: 0;
  white-space: pre;
}

.usage-note {
  font-size: 0.75rem;
  color: #9ca3af;
  margin: 0;
  line-height: 1.5;
}

.usage-note code {
  background: #f3f4f6;
  color: #374151;
  padding: 0.1rem 0.3rem;
  border-radius: 3px;
  font-size: 0.72rem;
}

/* IDリファレンス */
.ref-section {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
}

.ref-section-title {
  font-size: 0.75rem;
  font-weight: 700;
  color: #374151;
}

.ref-list {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.ref-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  padding: 0.3rem 0.5rem;
  background: #f9fafb;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
}

.ref-name {
  font-size: 0.8rem;
  color: #111827;
  display: flex;
  align-items: center;
  gap: 0.3rem;
}

.ref-empty {
  font-size: 0.75rem;
  color: #9ca3af;
  margin: 0;
  padding: 0.25rem 0;
}
</style>
