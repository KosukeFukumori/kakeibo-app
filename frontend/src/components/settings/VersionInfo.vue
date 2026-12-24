<template>
  <div class="version-info-section">
    <h3 class="section-title">バージョン情報</h3>

    <div class="info-row">
      <span class="info-label">ビルドハッシュ</span>
      <span class="info-value">{{ versionInfo?.version ?? '取得中...' }}</span>
    </div>
    <div class="info-row">
      <span class="info-label">ビルド日時</span>
      <span class="info-value">{{ versionInfo ? formatBuildTime(versionInfo.buildTime) : '取得中...' }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getVersionInfo, type VersionInfo } from '@/api/system'
import { formatBuildTime } from '@/utils/version'

const versionInfo = ref<VersionInfo | null>(null)

onMounted(async () => {
  try {
    versionInfo.value = await getVersionInfo()
  } catch {
    versionInfo.value = { version: '取得失敗', buildTime: '' }
  }
})
</script>

<style scoped>
.version-info-section {
  background: #fff;
  border-radius: 12px;
  padding: 1rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.section-title {
  font-size: 0.95rem;
  font-weight: 700;
  color: #111827;
  margin: 0 0 1rem;
}

.info-row {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.5rem 0;
  border-bottom: 1px solid #e5e7eb;
}

.info-row:last-child {
  border-bottom: none;
}

.info-label {
  width: 6.5rem;
  flex-shrink: 0;
  font-size: 0.82rem;
  font-weight: 600;
  color: #6b7280;
}

.info-value {
  font-size: 0.85rem;
  color: #111827;
  font-family: 'SFMono-Regular', Consolas, monospace;
}
</style>
