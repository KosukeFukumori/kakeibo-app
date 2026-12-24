<template>
  <div class="list-skeleton" role="status" aria-label="読み込み中">
    <div class="summary">
      <SkeletonBlock width="3rem" height="0.8rem" />
      <SkeletonBlock width="7rem" height="0.8rem" />
      <SkeletonBlock width="7rem" height="0.8rem" />
    </div>
    <div class="card">
      <div v-for="i in rows" :key="i" class="row">
        <div class="left">
          <SkeletonBlock :width="`${55 + ((i * 17) % 30)}%`" height="0.9rem" />
          <SkeletonBlock width="4.5rem" height="0.7rem" />
        </div>
        <div class="right">
          <SkeletonBlock width="5rem" height="0.9rem" />
          <SkeletonBlock width="4rem" height="0.7rem" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import SkeletonBlock from '@/components/common/SkeletonBlock.vue'

withDefaults(defineProps<{ rows?: number }>(), { rows: 8 })
</script>

<style scoped>
.summary {
  display: flex;
  gap: 0.75rem;
  padding: 0.6rem 0;
}

.card {
  background: #fff;
  border-radius: 12px;
  padding: 0.75rem 1rem;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}

.row {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  padding: 0.6rem 0;
  border-bottom: 1px solid #f3f4f6;
}

.row:last-child {
  border-bottom: none;
}

.left,
.right {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}

.left {
  flex: 1;
}

.right {
  align-items: flex-end;
}
</style>
