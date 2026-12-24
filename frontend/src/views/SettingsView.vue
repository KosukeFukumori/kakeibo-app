<template>
  <div class="settings-view">
    <div class="page-header">
      <h2 class="page-title">設定</h2>
      <button v-if="authStore.isAdmin" class="btn-admin" @click="router.push({ name: 'Admin' })">管理者設定</button>
    </div>

    <!-- アカウント情報 -->
    <div class="account-info">
      <span class="account-username">{{ authStore.username }}</span>
      <div class="account-actions">
        <button v-if="!authStore.isLdapUser" class="btn-change-password" @click="showChangePassword = true">パスワード変更</button>
        <button class="btn-logout" @click="handleLogout">ログアウト</button>
      </div>
    </div>

    <!-- パスワード変更モーダル -->
    <ChangePasswordModal v-if="showChangePassword" @close="showChangePassword = false" />

    <!-- タブ -->
    <div class="tabs">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        class="tab-btn"
        :class="{ active: activeTab === tab.key }"
        @click="activeTab = tab.key"
      >
        {{ tab.label }}
      </button>
    </div>

    <!-- タブ内容 -->
    <div class="tab-content">
      <CategoryManager v-if="activeTab === 'category'" />
      <PaymentMethodManager v-if="activeTab === 'payment'" />
      <RecurringTransactionManager v-if="activeTab === 'recurring'" />
      <RecentTransactionsView v-if="activeTab === 'recent'" />
      <ApiKeyManager v-if="activeTab === 'apikey'" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useMasterStore } from '@/stores/master'
import { useAuthStore } from '@/stores/auth'
import CategoryManager from '@/components/settings/CategoryManager.vue'
import PaymentMethodManager from '@/components/settings/PaymentMethodManager.vue'
import RecurringTransactionManager from '@/components/settings/RecurringTransactionManager.vue'
import ApiKeyManager from '@/components/settings/ApiKeyManager.vue'
import RecentTransactionsView from '@/views/RecentTransactionsView.vue'
import ChangePasswordModal from '@/components/settings/ChangePasswordModal.vue'

const authStore = useAuthStore()
const masterStore = useMasterStore()
const router = useRouter()
const route = useRoute()

async function handleLogout(): Promise<void> {
  await authStore.logout()
  router.push('/login')
}

interface Tab {
  key: string
  label: string
}

const DEFAULT_TAB = 'recent'

const tabs: Tab[] = [
  { key: DEFAULT_TAB, label: '操作履歴' },
  { key: 'recurring', label: '月次取引' },
  { key: 'category', label: 'カテゴリ' },
  { key: 'payment', label: '支払い方法' },
  { key: 'apikey', label: 'APIキー' },
]

const activeTab = computed<string>({
  get() {
    const tab = route.query.tab
    return typeof tab === 'string' && tabs.some((t) => t.key === tab) ? tab : DEFAULT_TAB
  },
  set(key) {
    router.replace({ query: { ...route.query, tab: key } })
  },
})
const showChangePassword = ref(false)

onMounted(async () => {
  await authStore.fetchProfile()
  if (!masterStore.isLoaded) {
    await masterStore.fetchAll()
  }
})
</script>

<style scoped>
.settings-view {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.page-title {
  font-size: 1.25rem;
  font-weight: 800;
  color: #111827;
  margin: 0;
}

.btn-admin {
  background: #faf5ff;
  color: #7c3aed;
  border: 1px solid #ddd6fe;
  border-radius: 6px;
  padding: 0.4rem 0.9rem;
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s;
}

.btn-admin:hover {
  background: #ede9fe;
}

.account-info {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 0.625rem 1rem;
}

.account-actions {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.btn-change-password {
  background: #f0f9ff;
  color: #0369a1;
  border: 1px solid #bae6fd;
  border-radius: 4px;
  padding: 0.3rem 0.75rem;
  font-size: 0.8rem;
  cursor: pointer;
  transition: background 0.2s;
}

.btn-change-password:hover {
  background: #e0f2fe;
}

.account-username {
  font-size: 0.875rem;
  color: #374151;
  font-weight: 600;
}

.btn-logout {
  background: #f3f4f6;
  color: #374151;
  border: 1px solid #e5e7eb;
  border-radius: 4px;
  padding: 0.3rem 0.75rem;
  font-size: 0.8rem;
  cursor: pointer;
  transition: background 0.2s;
}

.btn-logout:hover {
  background: #e5e7eb;
}

.tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 0;
  border-bottom: 2px solid #e5e7eb;
}

.tab-btn {
  background: none;
  border: none;
  border-bottom: 2px solid transparent;
  margin-bottom: -2px;
  padding: 0.5rem 1rem;
  font-size: 0.85rem;
  font-weight: 600;
  color: #6b7280;
  cursor: pointer;
  white-space: nowrap;
  transition: color 0.15s, border-color 0.15s;
}

.tab-btn:hover {
  color: #374151;
}

.tab-btn.active {
  color: var(--theme-color);
  border-bottom-color: var(--theme-color);
  background: #eff6ff;
  border-radius: 6px 6px 0 0;
}

.tab-content {
  min-height: 200px;
}
</style>
