<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'

import AppNav from '@/components/AppNav.vue'
import { sessionRedirect } from '@/router/sessionAccess'
import { SESSION_CHANGE_KEY, useAuthStore } from '@/stores/auth'
import '@/assets/ui.css'

const router = useRouter()
const auth = useAuthStore()

async function syncSession(external = false): Promise<void> {
  try {
    await (external ? auth.syncExternalSession() : auth.refreshSession())
  } catch {
    return
  }
  const route = router.currentRoute.value
  const target = sessionRedirect(route, auth)
  if (target) await router.replace(target)
}

function onStorage(event: StorageEvent): void {
  if (event.key === SESSION_CHANGE_KEY) void syncSession(true)
}

function onPageShow(event: PageTransitionEvent): void {
  if (event.persisted) void syncSession()
}

function onVisibilityChange(): void {
  if (document.visibilityState === 'visible') void syncSession()
}

onMounted(() => {
  window.addEventListener('pageshow', onPageShow)
  window.addEventListener('storage', onStorage)
  document.addEventListener('visibilitychange', onVisibilityChange)
})

onUnmounted(() => {
  window.removeEventListener('pageshow', onPageShow)
  window.removeEventListener('storage', onStorage)
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<template>
  <div class="app-shell">
    <AppNav v-if="!$route.meta.adminShell" />
    <component
      :is="$route.meta.adminShell ? 'div' : 'main'"
      :id="$route.meta.adminShell ? undefined : 'main-content'"
      class="app-main"
      :class="{
        'app-main--workspace': $route.meta.fullWidth,
        'app-main--admin': $route.meta.adminShell,
      }"
    >
      <router-view v-slot="{ Component, route }">
        <Transition name="route-fade" mode="out-in">
          <component :is="Component" v-if="Component" :key="route.meta.adminShell ? 'admin-shell' : route.path" />
        </Transition>
      </router-view>
    </component>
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
  padding: clamp(24px, 4vw, 44px) var(--page-gutter) 56px;
}

.app-main--workspace {
  max-width: none;
  padding: 14px clamp(12px, 2vw, 28px);
}

.app-main--admin {
  max-width: none;
  padding: 0;
  margin: 0;
}

@media (min-width: 820px) and (min-height: 540px) {
  .app-main--workspace {
    flex: 0 0 auto;
    height: calc(100dvh - 65px);
    overflow: hidden;
  }
}
</style>
