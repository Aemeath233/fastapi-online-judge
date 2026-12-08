<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import BrandLogo from '@/components/BrandLogo.vue'
import OjIcon, { type OjIconName } from '@/components/OjIcon.vue'
import { avatarStyle } from '@/composables/avatar'
import { setTheme, siteTheme, type SiteTheme } from '@/composables/theme'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const route = useRoute()
const router = useRouter()

const navLinksRef = ref<HTMLElement | null>(null)
const accountMenu = ref<HTMLDetailsElement | null>(null)
const loggingOut = ref(false)
const indicator = ref({ x: 0, width: 0, visible: false })

const mainLinks: Array<{ title: string; to: string }> = [
  { title: '题库', to: '/problems' },
  { title: '比赛', to: '/contests' },
  { title: '提交记录', to: '/submissions' },
  { title: '排行榜', to: '/rankings' },
]

const themeOptions: Array<{ value: SiteTheme; label: string; icon: OjIconName }> = [
  { value: 'system', label: '跟随系统', icon: 'monitor' },
  { value: 'light', label: '浅色', icon: 'sun' },
  { value: 'dark', label: '深色', icon: 'moon' },
]

const currentThemeOption = computed(
  () => themeOptions.find((opt) => opt.value === siteTheme.value) ?? themeOptions[0],
)

function cycleTheme(): void {
  const idx = themeOptions.findIndex((opt) => opt.value === siteTheme.value)
  const next = themeOptions[(idx + 1) % themeOptions.length]!
  setTheme(next.value)
}

const displayName = () => store.user?.nickname || store.user?.username || '账号'
const initialChar = () => displayName().trim().slice(0, 1).toUpperCase() || 'U'

function isLinkActive(to: string): boolean {
  return route.path === to || route.path.startsWith(`${to}/`)
}

function updateIndicator(): void {
  const container = navLinksRef.value
  if (!container) return
  const active = container.querySelector<HTMLElement>('a.is-active')
  if (!active || active.offsetWidth === 0) {
    indicator.value = { ...indicator.value, visible: false }
    return
  }
  indicator.value = {
    x: active.offsetLeft,
    width: active.offsetWidth,
    visible: true,
  }
}

function closeMenus(except?: HTMLDetailsElement | null): void {
  if (accountMenu.value && accountMenu.value !== except) accountMenu.value.removeAttribute('open')
}

function onToggleMenu(target: HTMLDetailsElement | null): void {
  if (target?.open) closeMenus(target)
}

function onDocumentClick(event: MouseEvent): void {
  const target = event.target as Node | null
  if (!target) return
  if (accountMenu.value?.contains(target)) return
  closeMenus()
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

let resizeObserver: ResizeObserver | null = null

watch(
  () => route.path,
  () => {
    closeMenus()
    void nextTick(updateIndicator)
  },
)

onMounted(() => {
  document.addEventListener('click', onDocumentClick)
  void nextTick(updateIndicator)
  if (typeof ResizeObserver !== 'undefined' && navLinksRef.value) {
    resizeObserver = new ResizeObserver(updateIndicator)
    resizeObserver.observe(navLinksRef.value)
  }
})

onBeforeUnmount(() => {
  document.removeEventListener('click', onDocumentClick)
  resizeObserver?.disconnect()
  resizeObserver = null
})
</script>

<template>
  <header class="nav">
    <div class="nav-inner">
      <router-link to="/" class="brand">
        <BrandLogo :size="26" />
        <span class="brand-text">FastAPI OJ</span>
      </router-link>

      <nav ref="navLinksRef" class="links" aria-label="主导航">
        <router-link
          v-for="link in mainLinks"
          :key="link.to"
          :to="link.to"
          :class="{ 'is-active': isLinkActive(link.to), 'current-section': route.path.startsWith(link.to + '/') }"
        >
          <span>{{ link.title }}</span>
        </router-link>
        <span
          class="nav-indicator"
          aria-hidden="true"
          :style="{
            transform: `translateX(${indicator.x}px)`,
            width: `${indicator.width}px`,
            opacity: indicator.visible ? 1 : 0,
          }"
        />
      </nav>

      <div class="account">
        <div class="theme-control">
          <button
            type="button"
            class="theme-toggle"
            :title="`外观主题：${currentThemeOption.label}（点击切换）`"
            :aria-label="`外观主题：${currentThemeOption.label}`"
            @click="cycleTheme"
          >
            <OjIcon :name="currentThemeOption.icon" :size="16" />
          </button>
          <select
            class="theme-select sr-only"
            tabindex="-1"
            aria-hidden="true"
            :value="siteTheme"
            @change="setTheme(($event.currentTarget as HTMLSelectElement).value as SiteTheme)"
          >
            <option value="system">随系统</option>
            <option value="light">浅色</option>
            <option value="dark">深色</option>
          </select>
        </div>

        <span class="nav-sep" aria-hidden="true" />

        <template v-if="store.isAuthenticated">
          <router-link v-if="store.isAdmin" to="/admin" class="admin-entry">
            <span>管理</span>
          </router-link>

          <details
            ref="accountMenu"
            class="menu"
            @toggle="onToggleMenu(accountMenu)"
            @keydown.esc="closeMenus()"
          >
            <summary class="menu-trigger whoami" :title="displayName()">
              <span class="avatar-badge" aria-hidden="true" :style="avatarStyle(store.user?.avatar_color)">{{ initialChar() }}</span>
              <span class="whoami-name">{{ displayName() }}</span>
              <OjIcon name="chevron-down" :size="13" class="caret" />
            </summary>
            <div class="menu-panel" @click="closeMenus()">
              <router-link to="/profile"><OjIcon name="user" :size="14" />个人中心</router-link>
              <router-link to="/settings"><OjIcon name="settings" :size="14" />账号设置</router-link>
              <button type="button" class="logout" :disabled="loggingOut" @click="onLogout">
                <OjIcon name="logout" :size="14" />
                <span>{{ loggingOut ? '退出中…' : '退出登录' }}</span>
              </button>
            </div>
          </details>
        </template>
        <template v-else>
          <router-link to="/login" class="login-link">登录</router-link>
          <router-link to="/register" class="register-link oj-button oj-button--primary">注册</router-link>
        </template>
      </div>
    </div>
  </header>
</template>

<style scoped>
.nav {
  position: sticky;
  top: 0;
  z-index: 40;
  background: var(--surface-glass);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--line);
  transition: background-color var(--dur-base) ease, border-color var(--dur-base) ease;
}

.nav-inner {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 6px 14px;
  max-width: calc(var(--content-width) + 2 * var(--page-gutter));
  box-sizing: border-box;
  margin: 0 auto;
  padding: 8px var(--page-gutter) 0;
}

.brand {
  display: inline-flex;
  width: fit-content;
  align-items: center;
  gap: 9px;
  color: var(--ink);
  font-size: 0.95rem;
  font-weight: 600;
  letter-spacing: -0.025em;
  text-decoration: none;
  white-space: nowrap;
  transition: opacity var(--dur-fast) ease;
}

.brand:hover {
  opacity: 0.9;
}

.links {
  position: relative;
  grid-column: 1 / -1;
  grid-row: 2;
  display: flex;
  gap: clamp(14px, 2.5vw, 24px);
  overflow-x: auto;
  scrollbar-width: none;
}

.links::-webkit-scrollbar {
  display: none;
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
  display: inline-flex;
  min-height: 40px;
  align-items: center;
  padding-inline: 2px;
  font-weight: 400;
  transition: color var(--dur-fast) ease;
}

.links a:hover,
.account a:hover,
.menu-trigger:hover {
  color: var(--ink);
}

.links a.router-link-active,
.links a.current-section,
.links a.is-active {
  color: var(--ink);
  font-weight: 600;
}

.nav-indicator {
  position: absolute;
  left: 0;
  bottom: 0;
  height: 2px;
  border-radius: 1px;
  background: var(--accent);
  pointer-events: none;
  transition:
    transform var(--dur-base) var(--ease-out),
    width var(--dur-base) var(--ease-out),
    opacity var(--dur-fast) ease;
}

.account {
  grid-column: 2;
  grid-row: 1;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}

.theme-control {
  position: relative;
  display: inline-flex;
  align-items: center;
}

.theme-toggle {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.theme-toggle:hover {
  background: var(--subtle);
  color: var(--ink);
}

.nav-sep {
  width: 1px;
  height: 16px;
  background: var(--line);
  margin-inline: 2px;
}

.login-link {
  padding: 5px 10px;
  border-radius: var(--radius-sm);
  font-weight: 500;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.login-link:hover {
  background: var(--subtle);
}

.account .register-link {
  min-height: 32px;
  padding: 5px 12px;
  font-size: 0.85rem;
}

.menu {
  position: relative;
}

.menu > summary {
  list-style: none;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  border-radius: var(--radius-sm);
  border: 1px solid transparent;
  transition: background-color var(--dur-fast) ease, border-color var(--dur-fast) ease;
}

.menu > summary::-webkit-details-marker {
  display: none;
}

.menu > summary:hover,
.menu[open] > summary {
  background: var(--subtle);
}

.account a.admin-entry {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: var(--radius-sm);
  color: var(--ink-secondary);
  font-weight: 500;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.account a.admin-entry:hover {
  background: var(--subtle);
  color: var(--ink);
}

.menu .whoami {
  color: var(--ink);
  font-weight: 500;
  padding-inline: 4px 8px;
}

.avatar-badge {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-size: 0.72rem;
  font-weight: 700;
  flex-shrink: 0;
}

.whoami-name {
  max-width: clamp(72px, 22vw, 136px);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.caret {
  color: var(--muted);
  transition: transform var(--dur-fast) var(--ease-out);
}

.menu[open] .caret {
  transform: rotate(180deg);
  color: var(--ink);
}

.menu-panel {
  position: absolute;
  right: 0;
  top: calc(100% + 8px);
  display: flex;
  flex-direction: column;
  gap: 2px;
  z-index: 30;
  min-width: 158px;
  padding: 5px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-elevated);
  box-shadow: var(--shadow-md);
  transform-origin: top right;
  animation: oj-dropdown-in var(--dur-fast) var(--ease-out) both;
}

.menu-panel a,
.menu-panel .logout {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 7px 10px;
  border-radius: var(--radius-sm);
  text-align: left;
  color: var(--ink);
  text-decoration: none;
  font-size: 0.875rem;
  font-weight: 400;
  background: transparent;
  border: 0;
  cursor: pointer;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.menu-panel a:hover,
.menu-panel .logout:hover {
  background: var(--subtle);
  color: var(--accent);
}

.menu-panel .logout {
  margin-top: 2px;
  border-top: 1px solid var(--line);
  border-radius: 0 0 var(--radius-sm) var(--radius-sm);
  padding-top: 9px;
  color: var(--danger);
}

.menu-panel .logout:hover {
  background: var(--hard-bg);
  color: var(--hard);
}

.logout:disabled {
  opacity: 0.6;
  cursor: default;
}

@media (min-width: 760px) {
  .nav-inner {
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
    gap: 16px;
    padding-block: 0;
    min-height: 56px;
  }

  .brand {
    justify-self: start;
  }

  .links {
    grid-area: 1 / 2;
    justify-self: center;
    align-self: stretch;
    gap: clamp(20px, 2.8vw, 34px);
  }

  .links a {
    min-height: 56px;
  }

  .account {
    grid-area: 1 / 3;
    justify-self: end;
    gap: 8px;
  }
}

@media (max-width: 420px) {
  .brand-text {
    font-size: 0.9rem;
  }
}
</style>
