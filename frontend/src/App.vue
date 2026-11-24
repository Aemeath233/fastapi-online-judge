<script setup lang="ts">
import AppNav from '@/components/AppNav.vue'
import '@/assets/ui.css'
</script>

<template>
  <div class="app-shell">
    <AppNav />
    <main id="main-content" class="app-main">
      <router-view />
    </main>
  </div>
</template>

<style>
.app-shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.app-main {
  flex: 1;
  width: 100%;
  max-width: calc(var(--content-width) + 2 * var(--page-gutter));
  box-sizing: border-box;
  margin: 0 auto;
  padding: clamp(24px, 4vw, 48px) var(--page-gutter) 56px;
}
</style>
