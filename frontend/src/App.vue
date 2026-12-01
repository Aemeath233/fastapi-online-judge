<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'

import AppNav from '@/components/AppNav.vue'
import { sessionRedirect } from '@/router/sessionAccess'
import { useAuthStore } from '@/stores/auth'
import '@/assets/ui.css'

const router = useRouter()
const auth = useAuthStore()

async function syncSession(): Promise<void> {
  try {
    await auth.refreshSession()
  } catch {
    return
  }
  const route = router.currentRoute.value
  const target = sessionRedirect(route, auth)
  if (target) await router.replace(target)
}

function onPageShow(event: PageTransitionEvent): void {
  if (event.persisted) void syncSession()
}

function onVisibilityChange(): void {
  if (document.visibilityState === 'visible') void syncSession()
}

onMounted(() => {
  window.addEventListener('pageshow', onPageShow)
  document.addEventListener('visibilitychange', onVisibilityChange)
})

onUnmounted(() => {
  window.removeEventListener('pageshow', onPageShow)
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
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
