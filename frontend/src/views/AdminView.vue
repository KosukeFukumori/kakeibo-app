<template>
  <div class="admin-view">
    <!-- 上部バー -->
    <div class="admin-topbar">
      <button class="btn-back" @click="router.push('/settings')">← 設定に戻る</button>
      <span class="topbar-title">管理者設定</span>
    </div>

    <!-- コンテンツ -->
    <div class="admin-body">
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
        <AccountManager v-if="activeTab === 'account'" />
        <UserManager v-if="activeTab === 'user'" />
        <AiSettings v-if="activeTab === 'ai'" />
        <MaintenanceSettings v-if="activeTab === 'maintenance'" />
        <VersionInfo v-if="activeTab === 'version'" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import AccountManager from '@/components/settings/AccountManager.vue'
import UserManager from '@/components/settings/UserManager.vue'
import AiSettings from '@/components/settings/AiSettings.vue'
import MaintenanceSettings from '@/components/settings/MaintenanceSettings.vue'
import VersionInfo from '@/components/settings/VersionInfo.vue'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()

// 非管理者はリダイレクト
onMounted(async () => {
  await authStore.fetchProfile()
  if (!authStore.isAdmin) {
    router.replace('/settings')
  }
})

const DEFAULT_TAB = 'account'

const tabs = [
  { key: DEFAULT_TAB, label: 'アカウント管理' },
  { key: 'user', label: 'ユーザー管理' },
  { key: 'ai', label: 'AI設定' },
  { key: 'maintenance', label: 'メンテナンス' },
  { key: 'version', label: 'バージョン情報' },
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
</script>

<style scoped>
.admin-view {
  --theme-color: #2563eb;
  display: flex;
  flex-direction: column;
  min-height: 100dvh;
}

/* 上部バー */
.admin-topbar {
  position: sticky;
  top: 0;
  z-index: 100;
  display: flex;
  align-items: center;
  gap: 1rem;
  padding: 0 1rem;
  height: 56px;
  background: #1f2937;
  color: #fff;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.2);
  flex-shrink: 0;
  /* #app の max-width（1280px）による中央寄せの影響を受けず、画面幅いっぱいに表示する */
  width: 100vw;
  margin-left: calc(50% - 50vw);
  margin-right: calc(50% - 50vw);
}

.btn-back {
  background: rgba(255, 255, 255, 0.12);
  color: #fff;
  border: 1px solid rgba(255, 255, 255, 0.25);
  border-radius: 6px;
  padding: 0.35rem 0.8rem;
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: background 0.2s;
}

.btn-back:hover {
  background: rgba(255, 255, 255, 0.22);
}

.topbar-title {
  font-size: 1rem;
  font-weight: 700;
  letter-spacing: 0.02em;
}

/* コンテンツエリア */
.admin-body {
  flex: 1;
  padding: 1rem;
  max-width: 900px;
  width: 100%;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 0;
}

@media (min-width: 768px) {
  .admin-body {
    padding: 1.5rem;
  }
}

/* タブ */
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
  padding: 0.5rem 1.25rem;
  font-size: 0.9rem;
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
  color: #1f2937;
  border-bottom-color: #1f2937;
  background: #f3f4f6;
  border-radius: 6px 6px 0 0;
}

.tab-content {
  padding-top: 1rem;
  min-height: 200px;
}
</style>
