<template>
  <div class="category-manager">
    <div class="section-header">
      <h3>カテゴリ管理</h3>
      <button class="btn-add" @click="openForm()">+ 追加</button>
    </div>

    <draggable
      v-model="categoryList"
      item-key="id"
      handle=".drag-handle"
      tag="ul"
      class="item-list"
      :animation="150"
      :delay="200"
      :delay-on-touch-only="true"
      @end="onSortEnd"
    >
      <template #item="{ element: cat }">
        <li class="item">
          <span class="drag-handle" title="ドラッグして並び替え">⠿</span>
          <div class="item-info">
            <span v-if="cat.icon" class="item-icon">{{ cat.icon }}</span>
            <span class="item-name">{{ cat.name }}</span>
          </div>
          <div class="item-actions">
            <button class="action-btn" @click="openForm(cat)">編集</button>
            <button class="action-btn danger" @click="handleDelete(cat.id, cat.name)">削除</button>
          </div>
        </li>
      </template>
    </draggable>

    <!-- 追加・編集フォーム -->
    <div v-if="showForm" class="form-overlay">
      <div class="form-card">
        <h4>{{ editTarget ? 'カテゴリを編集' : 'カテゴリを追加' }}</h4>
        <form @submit.prevent="handleSubmit">
          <div class="form-group">
            <label class="form-label">名前 <span class="required">*</span></label>
            <input v-model="form.name" type="text" class="form-input" required maxlength="100" />
          </div>
          <div class="form-group">
            <label class="form-label">アイコン（絵文字）</label>
            <input v-model="form.icon" type="text" class="form-input" maxlength="10" placeholder="例: 🍽️" />
          </div>
          <p v-if="errorMsg" class="error-msg">{{ errorMsg }}</p>
          <div class="form-actions">
            <button type="button" class="btn btn-cancel" @click="showForm = false">キャンセル</button>
            <button type="submit" class="btn btn-submit" :disabled="isSubmitting">
              {{ isSubmitting ? '保存中...' : '保存' }}
            </button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import draggable from 'vuedraggable'
import { useMasterStore } from '@/stores/master'
import { useConfirm } from '@/stores/confirm'
import { useToast } from '@/stores/toast'
import { useScrollLock } from '@/composables/useScrollLock'
import type { CategoryResponse } from '@/types'

const confirm = useConfirm()
const toast = useToast()

const masterStore = useMasterStore()

const showForm = ref(false)
const editTarget = ref<CategoryResponse | null>(null)

// モーダル表示中は背景のスクロールをロックする
useScrollLock(showForm)
const isSubmitting = ref(false)
const errorMsg = ref('')

const form = reactive({
  name: '',
  icon: '',
})

function openForm(cat?: CategoryResponse): void {
  editTarget.value = cat ?? null
  form.name = cat?.name ?? ''
  form.icon = cat?.icon ?? ''
  errorMsg.value = ''
  showForm.value = true
}

async function handleSubmit(): Promise<void> {
  isSubmitting.value = true
  errorMsg.value = ''
  try {
    const data = {
      name: form.name,
      icon: form.icon || null,
      sort_order: editTarget.value?.sort_order ?? masterStore.categories.length,
    }
    if (editTarget.value) {
      await masterStore.editCategory(editTarget.value.id, data)
    } else {
      await masterStore.addCategory(data)
    }
    showForm.value = false
  } catch {
    errorMsg.value = '保存に失敗しました'
  } finally {
    isSubmitting.value = false
  }
}

async function handleDelete(id: string, name: string): Promise<void> {
  if (!await confirm(`「${name}」を削除しますか？\nこの操作は元に戻せません。`, { dangerous: true })) return
  try {
    await masterStore.removeCategory(id)
  } catch {
    toast('削除に失敗しました。使用中のカテゴリは削除できない場合があります。', 'error')
  }
}

// ---- ドラッグ&ドロップ ----
const categoryList = computed({
  get: () => masterStore.categories,
  set: (val) => { masterStore.categories = val },
})

async function onSortEnd(): Promise<void> {
  await masterStore.reorderCategoriesList(masterStore.categories.map((c) => c.id))
}
</script>

<style scoped>
.category-manager {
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

.section-header h3 {
  font-size: 0.95rem;
  font-weight: 700;
  margin: 0;
  color: #111827;
}

.btn-add {
  background: var(--theme-color);
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.4rem 0.75rem;
  font-size: 0.8rem;
  cursor: pointer;
}

.item-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0;
}

.item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.625rem 0;
  border-bottom: 1px solid #f3f4f6;
  border-top: 2px solid transparent;
  transition: background 0.1s;
  cursor: default;
}

.item:last-child {
  border-bottom: none;
}

.drag-handle {
  font-size: 1.1rem;
  color: #d1d5db;
  cursor: grab;
  padding: 0 0.4rem 0 0;
  flex-shrink: 0;
}

.item-info {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex: 1;
  min-width: 0;
}

.item-icon {
  font-size: 1.1rem;
}

.item-name {
  font-size: 0.9rem;
  color: #111827;
}

.item-actions {
  display: flex;
  gap: 0.5rem;
}

.action-btn {
  background: none;
  border: 1px solid #d1d5db;
  border-radius: 4px;
  padding: 0.25rem 0.6rem;
  font-size: 0.75rem;
  color: #374151;
  cursor: pointer;
}

.action-btn.danger {
  color: #dc2626;
  border-color: #fca5a5;
}

.action-btn:hover {
  background: #f3f4f6;
}

.action-btn.danger:hover {
  background: #fef2f2;
}

/* フォームオーバーレイ */
.form-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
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

.form-card {
  background: #fff;
  border-radius: 12px;
  padding: 1.5rem;
  width: 100%;
  max-width: 400px;
  animation: cardScaleIn 0.2s ease;
}

@keyframes cardScaleIn {
  from { opacity: 0; transform: scale(0.96) translateY(-8px); }
  to { opacity: 1; transform: scale(1) translateY(0); }
}

.form-card h4 {
  margin: 0 0 1rem;
  font-size: 1rem;
  font-weight: 700;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  margin-bottom: 0.75rem;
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
  border-radius: 6px;
  padding: 0.5rem 0.625rem;
  font-size: 0.9rem;
  width: 100%;
  box-sizing: border-box;
}

.error-msg {
  font-size: 0.8rem;
  color: #dc2626;
  background: #fef2f2;
  padding: 0.4rem 0.6rem;
  border-radius: 4px;
}

.form-actions {
  display: flex;
  gap: 0.5rem;
  margin-top: 1rem;
}

.btn {
  flex: 1;
  padding: 0.625rem;
  border-radius: 6px;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  border: none;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-cancel {
  background: #f3f4f6;
  color: #374151;
}

.btn-submit {
  background: var(--theme-color);
  color: #fff;
}
</style>
