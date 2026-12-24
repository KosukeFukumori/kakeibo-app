<template>
  <div class="dashboard-skeleton" role="status" aria-label="読み込み中">
    <!-- 残高カード -->
    <SkeletonBlock height="9.5rem" radius="12px" />

    <!-- 今月の収支 -->
    <div class="card">
      <SkeletonBlock width="6rem" height="0.9rem" />
      <div class="summary-grid">
        <SkeletonBlock v-for="i in 3" :key="i" height="3.5rem" radius="8px" />
      </div>
    </div>

    <!-- カード年間利用額 -->
    <div class="card">
      <SkeletonBlock width="8rem" height="0.9rem" />
      <div class="rows">
        <SkeletonBlock v-for="i in 2" :key="i" height="2.25rem" radius="8px" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import SkeletonBlock from '@/components/common/SkeletonBlock.vue'
</script>

<style scoped>
.dashboard-skeleton {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.card {
  background: #fff;
  border-radius: 12px;
  padding: 1.25rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0.75rem;
}

.rows {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}
</style>
