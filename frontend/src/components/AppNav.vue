<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { setTheme, siteTheme, type SiteTheme } from '@/composables/theme'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const route = useRoute()
const router = useRouter()

const accountMenu = ref<HTMLDetailsElement | null>(null)
const adminMenu = ref<HTMLDetailsElement | null>(null)
const loggingOut = ref(false)
const mainLinks = [
  { title: '题库', to: '/problems' },
  { title: '比赛', to: '/contests' },
  { title: '提交记录', to: '/submissions' },
  { title: '排行榜', to: '/rankings' },
]

const displayName = () => store.user?.nickname || store.user?.username || '账号'

function closeMenus(): void {
  accountMenu.value?.removeAttribute('open')
  adminMenu.value?.removeAttribute('open')
}

async function onLogout(): Promise<void> {
  if (loggingOut.value) return
  closeMenus()
  loggingOut.value = true
  try {
    const loggedOut = await store.logout()
    if (!loggedOut) return
    await router.replace({ name: 'home' })
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '退出失败，请稍后重试')
  } finally {
    loggingOut.value = false
  }
}
</script>

<template>
  <header class="nav">
    <div class="nav-inner">
      <router-link to="/" class="brand">
        <span class="brand-mark" aria-hidden="true">{ }</span>
        FastAPI OJ
      </router-link>

      <nav class="links" aria-label="主导航">
        <router-link
          v-for="link in mainLinks"
          :key="link.to"
          :to="link.to"
          :class="{ 'current-section': route.path.startsWith(link.to + '/') }"
        >
          {{ link.title }}
        </router-link>
      </nav>

      <div class="account">
        <select class="theme-select" aria-label="外观" :value="siteTheme"
          @change="setTheme(($event.currentTarget as HTMLSelectElement).value as SiteTheme)">
          <option value="system">随系统</option>
          <option value="light">浅色</option>
          <option value="dark">深色</option>
        </select>
        <template v-if="store.isAuthenticated">
          <details v-if="store.isAdmin" ref="adminMenu" class="menu" @keydown.esc="closeMenus">
            <summary class="menu-trigger">管理</summary>
            <div class="menu-panel" @click="closeMenus">
              <router-link to="/admin/problems">题目管理</router-link>
              <router-link to="/admin/problem-lists">精选题单</router-link>
              <router-link to="/admin/contests">比赛管理</router-link>
              <router-link to="/admin/users">用户管理</router-link>
              <router-link to="/admin/ops">运维</router-link>
              <router-link to="/admin/settings">系统设置</router-link>
            </div>
          </details>

          <details ref="accountMenu" class="menu" @keydown.esc="closeMenus">
            <summary class="menu-trigger whoami" :title="displayName()">
              {{ displayName() }}
            </summary>
            <div class="menu-panel" @click="closeMenus">
              <router-link to="/profile">个人中心</router-link>
              <router-link to="/settings">账号设置</router-link>
              <button type="button" class="logout" :disabled="loggingOut" @click="onLogout">
                {{ loggingOut ? '退出中…' : '退出登录' }}
              </button>
            </div>
          </details>
        </template>
        <template v-else>
          <router-link to="/login" class="login-link">登录</router-link>
          <router-link to="/register" class="register-link oj-button">注册</router-link>
        </template>
      </div>
    </div>
  </header>
</template>

<style scoped>
.nav {
  background: var(--surface);
  border-bottom: 1px solid var(--line);
}

.nav-inner {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px 16px;
  max-width: calc(var(--content-width) + 2 * var(--page-gutter));
  box-sizing: border-box;
  margin: 0 auto;
  padding: 10px var(--page-gutter) 0;
}

.brand {
  display: inline-flex;
  width: fit-content;
  align-items: center;
  gap: 9px;
  color: var(--ink);
  font-size: 1rem;
  font-weight: 800;
  letter-spacing: -0.045em;
  text-decoration: none;
  white-space: nowrap;
}

.brand-mark {
  display: grid;
  width: 32px;
  height: 32px;
  place-items: center;
  border-radius: 8px;
  background: var(--accent-strong);
  color: var(--on-accent);
  font: 600 0.85rem/1 var(--mono);
}

.links {
  grid-column: 1 / -1;
  grid-row: 2;
  display: flex;
  gap: clamp(8px, 4vw, 24px);
}

.links a,
.account a,
.menu-trigger {
  color: var(--muted);
  text-decoration: none;
  font-size: 0.875rem;
  white-space: nowrap;
}

.links a {
  box-sizing: border-box;
  display: flex;
  min-height: 44px;
  align-items: center;
  border-bottom: 2px solid transparent;
  font-weight: 550;
}

.links a:hover,
.account a:hover,
.menu-trigger:hover {
  color: var(--accent);
}

.links a.router-link-active,
.links a.current-section {
  color: var(--accent);
  border-bottom-color: var(--accent);
  font-weight: 700;
}

.account {
  grid-column: 2;
  grid-row: 1;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
}

.account .register-link {
  min-height: 36px;
  padding-inline: 11px;
}

.menu {
  position: relative;
}

.menu > summary {
  list-style: none;
  cursor: pointer;
  padding: 8px 9px;
  border-radius: 7px;
}

.menu > summary::-webkit-details-marker {
  display: none;
}

.menu > summary:hover,
.menu[open] > summary {
  background: var(--subtle);
}

.menu .whoami {
  display: block;
  max-width: clamp(88px, 27vw, 156px);
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--ink);
  font-weight: 650;
}

.whoami::after {
  content: '⌄';
  color: var(--accent);
  margin-left: 6px;
}

.menu-panel {
  position: absolute;
  right: 0;
  top: calc(100% + 4px);
  display: flex;
  flex-direction: column;
  z-index: 20;
  min-width: 140px;
  padding: 6px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--surface);
  box-shadow: 0 12px 28px rgb(24 44 39 / 12%);
}

.menu-panel a,
.menu-panel .logout {
  display: block;
  padding: 9px 10px;
  border-radius: 6px;
  text-align: left;
  color: var(--ink);
  text-decoration: none;
  font-size: 0.875rem;
  background: transparent;
  border: 0;
  cursor: pointer;
}

.menu-panel a:hover,
.menu-panel .logout:hover {
  background: var(--subtle);
}

.logout:disabled {
  opacity: 0.6;
  cursor: default;
}

@media (min-width: 760px) {
  .nav-inner {
    grid-template-columns: auto minmax(0, 1fr) auto;
    gap: clamp(18px, 4vw, 54px);
    padding-block: 0;
    min-height: 64px;
  }

  .links {
    grid-area: 1 / 2;
    align-self: stretch;
  }

  .account {
    grid-area: 1 / 3;
    gap: 14px;
  }
}
.theme-select {
  min-height: 32px;
  padding-inline: 5px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--surface);
  color: var(--ink);
  font-size: .75rem;
}
</style>
