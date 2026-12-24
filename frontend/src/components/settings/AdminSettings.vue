<template>
  <div class="admin-settings">
    <AccountManager />
    <UserManager />
    <AiSettings />
  </div>
</template>

<script setup lang="ts">
import AccountManager from './AccountManager.vue'
import UserManager from './UserManager.vue'
import AiSettings from './AiSettings.vue'
</script>

<style scoped>
.admin-settings {
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
}
</style>
