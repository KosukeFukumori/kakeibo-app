<template>
  <nav class="app-nav" :class="{ collapsed: collapsed }" aria-label="メインナビゲーション">
    <!-- PC版のみ: ロゴ + トグルボタン -->
    <div class="pc-header">
      <div class="nav-brand">
        <img src="/logo.svg" alt="家計簿" class="nav-logo" />
        <span class="nav-wordmark">家計簿</span>
      </div>
      <button
        class="toggle-btn"
        :aria-label="collapsed ? 'サイドバーを展開' : 'サイドバーを折りたたむ'"
        :title="collapsed ? 'サイドバーを展開' : 'サイドバーを折りたたむ'"
        @click="$emit('toggle')"
      >
        <ChevronRight v-if="collapsed" :size="18" :stroke-width="1.75" />
        <ChevronLeft v-else :size="18" :stroke-width="1.75" />
      </button>
    </div>

    <router-link to="/" class="nav-item" :class="{ active: route.name === 'Dashboard' }" aria-label="ホーム">
      <span class="nav-icon" aria-hidden="true"><House :size="20" :stroke-width="1.75" /></span>
      <span class="nav-label">ホーム</span>
    </router-link>
    <router-link
      to="/transactions"
      class="nav-item"
      :class="{ active: route.name === 'TransactionList' }"
      aria-label="取引一覧"
    >
      <span class="nav-icon" aria-hidden="true"><List :size="20" :stroke-width="1.75" /></span>
      <span class="nav-label">取引</span>
    </router-link>
    <router-link
      to="/import"
      class="nav-item"
      :class="{ active: route.name === 'PdfImport' }"
      aria-label="PDF取込"
    >
      <span class="nav-icon" aria-hidden="true"><FileInput :size="20" :stroke-width="1.75" /></span>
      <span class="nav-label">取込</span>
    </router-link>
    <router-link
      to="/receipt-items"
      class="nav-item"
      :class="{ active: route.name === 'ReceiptItems' }"
      aria-label="レシート一覧"
    >
      <span class="nav-icon" aria-hidden="true"><ReceiptText :size="20" :stroke-width="1.75" /></span>
      <span class="nav-label">レシート</span>
    </router-link>
    <button class="nav-item nav-add" aria-label="取引を追加" @click="$emit('openTransactionForm')">
      <span class="nav-icon add-icon" aria-hidden="true"><Plus :size="20" :stroke-width="2" /></span>
      <span class="nav-label">追加</span>
    </button>
    <router-link
      to="/settings"
      class="nav-item"
      :class="{ active: route.name === 'Settings' }"
      aria-label="設定"
    >
      <span class="nav-icon" aria-hidden="true"><Settings :size="20" :stroke-width="1.75" /></span>
      <span class="nav-label">設定</span>
    </router-link>
  </nav>
</template>

<script setup lang="ts">
import { useRoute } from 'vue-router'
import {
  ChevronLeft,
  ChevronRight,
  FileInput,
  House,
  List,
  Plus,
  ReceiptText,
  Settings,
} from '@lucide/vue'

defineProps<{
  collapsed: boolean
}>()

defineEmits<{
  toggle: []
  openTransactionForm: []
}>()

const route = useRoute()
</script>

<style scoped>
/* -------- モバイル（デフォルト） -------- */
.app-nav {
  position: fixed;
  bottom: 0;
  left: 0;
  right: 0;
  height: 60px;
  background: #fff;
  border-top: 1px solid #e5e7eb;
  display: flex;
  align-items: center;
  justify-content: space-around;
  z-index: 100;
  box-shadow: 0 -2px 8px rgba(0, 0, 0, 0.08);
}

.pc-header,
.pc-footer {
  display: none;
}

.nav-item {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  text-decoration: none;
  color: #6b7280;
  font-size: 0.7rem;
  padding: 0.5rem 1rem;
  border-radius: 8px;
  transition: color 0.2s, background 0.2s;
  background: none;
  border: none;
  cursor: pointer;
  flex: 1;
}

.nav-item.active {
  color: var(--theme-color);
  background: var(--theme-color-bg);
}

.nav-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  line-height: 1;
}

.nav-label {
  font-size: 0.65rem;
}

.nav-add {
  display: none;
  color: #fff;
}

.add-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  background: var(--theme-color);
  border-radius: 50%;
  line-height: 1;
  color: #fff;
  font-style: normal;
}

/* -------- PC版 -------- */
@media (min-width: 768px) {
  .app-nav {
    position: fixed;
    top: 0;
    left: 0;
    bottom: 0;
    right: auto;
    width: 200px;
    height: auto;
    flex-direction: column;
    justify-content: flex-start;
    align-items: stretch;
    padding: 0;
    border-top: none;
    border-right: 1px solid #e5e7eb;
    box-shadow: 2px 0 8px rgba(0, 0, 0, 0.05);
    overflow: hidden;
    transition: width 0.2s ease;
  }

  /* 折りたたみ時 */
  .app-nav.collapsed {
    width: 52px;
  }

  /* PC版ヘッダー部分（ロゴ + トグルボタン） */
  .pc-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 0.75rem;
    height: 56px;
    border-bottom: 1px solid #e5e7eb;
    flex-shrink: 0;
    overflow: hidden;
  }

  .nav-brand {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    min-width: 0;
  }

  .nav-logo {
    height: 32px;
    width: auto;
    display: block;
    flex-shrink: 0;
  }

  .nav-wordmark {
    font-size: 1rem;
    font-weight: 700;
    letter-spacing: 0.05em;
    color: var(--color-text-primary, #111827);
    white-space: nowrap;
  }

  .toggle-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    background: none;
    border: none;
    cursor: pointer;
    color: #9ca3af;
    padding: 0.2rem 0.3rem;
    border-radius: 4px;
    line-height: 1;
    flex-shrink: 0;
    transition: background 0.15s, color 0.15s;
  }

  .toggle-btn:hover {
    background: #f3f4f6;
    color: #374151;
  }

  /* 折りたたみ時: ロゴ非表示、トグルのみ */
  .collapsed .pc-header {
    justify-content: center;
    padding: 0;
  }

  .collapsed .nav-brand {
    display: none;
  }

  /* ナビアイテム */
  .nav-item {
    flex-direction: row;
    justify-content: flex-start;
    gap: 0.75rem;
    padding: 0.75rem 1.25rem;
    font-size: 0.9rem;
    border-radius: 0;
    width: 100%;
    flex: none;
    white-space: nowrap;
    overflow: hidden;
  }

  /* アクティブ項目: 左端にテーマ色のインジケーターバー */
  .nav-item.active::before {
    content: '';
    position: absolute;
    left: 0;
    top: 0;
    bottom: 0;
    width: 3px;
    background: var(--theme-color);
  }

  .nav-label {
    font-size: 0.9rem;
  }

  /* 折りたたみ時: ラベル非表示、アイコン中央 */
  .collapsed .nav-item {
    justify-content: center;
    padding: 0.75rem 0;
  }

  .collapsed .nav-label {
    display: none;
  }

  .add-icon {
    background: transparent;
    width: auto;
    height: auto;
    color: inherit;
  }
}
</style>
