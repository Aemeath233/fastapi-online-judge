<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import OjIcon, { type OjIconName } from '@/components/OjIcon.vue'
import { avatarStyle } from '@/composables/avatar'
import { setTheme, siteTheme, type SiteTheme } from '@/composables/theme'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const route = useRoute()
const router = useRouter()

const navLinksRef = ref<HTMLElement | null>(null)
const accountMenu = ref<HTMLDetailsElement | null>(null)
const adminMenu = ref<HTMLDetailsElement | null>(null)
const loggingOut = ref(false)
const indicator = ref({ x: 0, width: 0, visible: false })

const mainLinks: Array<{ title: string; to: string; icon: OjIconName }> = [
  { title: '题库', to: '/problems', icon: 'book' },
  { title: '比赛', to: '/contests', icon: 'trophy' },
  { title: '提交记录', to: '/submissions', icon: 'history' },
  { title: '排行榜', to: '/rankings', icon: 'chart' },
]

const themeOptions: Array<{ value: SiteTheme; label: string; icon: OjIconName }> = [
  { value: 'system', label: '跟随系统', icon: 'monitor' },
  { value: 'light', label: '浅色', icon: 'sun' },
  { value: 'dark', label: '深色', icon: 'moon' },
]

const activeThemeIndex = computed(() => {
  const idx = themeOptions.findIndex((opt) => opt.value === siteTheme.value)
  return idx >= 0 ? idx : 0
})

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
  if (adminMenu.value && adminMenu.value !== except) adminMenu.value.removeAttribute('open')
}

function onToggleMenu(target: HTMLDetailsElement | null): void {
  if (target?.open) closeMenus(target)
}

function onDocumentClick(event: MouseEvent): void {
  const target = event.target as Node | null
  if (!target) return
  if (accountMenu.value?.contains(target) || adminMenu.value?.contains(target)) return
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
        <span class="brand-mark" aria-hidden="true">
          <OjIcon name="code" :size="17" />
        </span>
        <span class="brand-text">FastAPI OJ</span>
      </router-link>

      <nav ref="navLinksRef" class="links" aria-label="主导航">
        <router-link
          v-for="link in mainLinks"
          :key="link.to"
          :to="link.to"
          :class="{ 'is-active': isLinkActive(link.to), 'current-section': route.path.startsWith(link.to + '/') }"
        >
          <OjIcon :name="link.icon" :size="15" />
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
        <div class="theme-switcher" role="group" aria-label="外观主题">
          <span
            class="theme-thumb"
            aria-hidden="true"
            :style="{ transform: `translateX(${activeThemeIndex * 100}%)` }"
          />
          <button
            v-for="opt in themeOptions"
            :key="opt.value"
            type="button"
            class="theme-btn"
            :title="opt.label"
            :aria-label="opt.label"
            :aria-pressed="siteTheme === opt.value"
            @click="setTheme(opt.value)"
          >
            <OjIcon :name="opt.icon" :size="14" />
          </button>
          <select
            class="theme-select sr-only"
            aria-label="外观"
            :value="siteTheme"
            @change="setTheme(($event.currentTarget as HTMLSelectElement).value as SiteTheme)"
          >
            <option value="system">随系统</option>
            <option value="light">浅色</option>
            <option value="dark">深色</option>
          </select>
        </div>

        <template v-if="store.isAuthenticated">
          <details
            v-if="store.isAdmin"
            ref="adminMenu"
            class="menu"
            @toggle="onToggleMenu(adminMenu)"
            @keydown.esc="closeMenus()"
          >
            <summary class="menu-trigger admin-trigger">
              <OjIcon name="shield" :size="14" />
              <span>管理</span>
            </summary>
            <div class="menu-panel" @click="closeMenus()">
              <router-link to="/admin/problems"><OjIcon name="book" :size="14" />题目管理</router-link>
              <router-link to="/admin/problem-lists"><OjIcon name="bookmark" :size="14" />精选题单</router-link>
              <router-link to="/admin/contests"><OjIcon name="trophy" :size="14" />比赛管理</router-link>
              <router-link to="/admin/users"><OjIcon name="user" :size="14" />用户管理</router-link>
              <router-link to="/admin/ops"><OjIcon name="terminal" :size="14" />运维</router-link>
              <router-link to="/admin/settings"><OjIcon name="settings" :size="14" />系统设置</router-link>
            </div>
          </details>

          <details
            ref="accountMenu"
            class="menu"
            @toggle="onToggleMenu(accountMenu)"
            @keydown.esc="closeMenus()"
          >
            <summary class="menu-trigger whoami" :title="displayName()">
              <span class="avatar-badge" aria-hidden="true" :style="avatarStyle(store.user?.avatar_color)">{{ initialChar() }}</span>
              <span class="whoami-name">{{ displayName() }}</span>
              <OjIcon name="chevron-down" :size="14" class="caret" />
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
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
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
  padding: 10px var(--page-gutter) 0;
}

.brand {
  display: inline-flex;
  width: fit-content;
  align-items: center;
  gap: 10px;
  color: var(--ink);
  font-size: 1.025rem;
  font-weight: 800;
  letter-spacing: -0.04em;
  text-decoration: none;
  white-space: nowrap;
}

.brand-mark {
  display: grid;
  width: 34px;
  height: 34px;
  place-items: center;
  border-radius: 10px;
  border: 1px solid var(--btn-primary-border);
  background: var(--brand-gradient);
  color: var(--on-accent);
  box-shadow: 0 2px 6px var(--accent-glow);
  transition: transform var(--dur-fast) var(--ease-spring), box-shadow var(--dur-fast) ease;
}

:global(:root[data-theme='dark']) .brand-mark {
  box-shadow: none;
}

.brand:hover .brand-mark {
  transform: rotate(-6deg) scale(1.06);
  box-shadow: 0 4px 10px var(--accent-glow);
}

.links {
  position: relative;
  grid-column: 1 / -1;
  grid-row: 2;
  display: flex;
  gap: clamp(8px, 3vw, 22px);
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
  min-height: 44px;
  align-items: center;
  gap: 7px;
  padding-inline: 2px;
  font-weight: 550;
  transition: color var(--dur-fast) ease;
}

.links a:hover,
.account a:hover,
.menu-trigger:hover {
  color: var(--accent-strong);
}

.links a.router-link-active,
.links a.current-section,
.links a.is-active {
  color: var(--accent-strong);
  font-weight: 700;
}

.nav-indicator {
  position: absolute;
  left: 0;
  bottom: 0;
  height: 2.5px;
  border-radius: 2px 2px 0 0;
  background: linear-gradient(90deg, var(--accent), var(--accent-strong));
  pointer-events: none;
  transition:
    transform var(--dur-base) var(--ease-spring),
    width var(--dur-base) var(--ease-spring),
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

.theme-switcher {
  position: relative;
  display: inline-grid;
  grid-template-columns: repeat(3, 28px);
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--subtle);
}

.theme-thumb {
  position: absolute;
  top: 3px;
  left: 3px;
  width: 28px;
  height: 26px;
  border-radius: 999px;
  background: var(--surface);
  box-shadow: var(--shadow-xs);
  transition: transform var(--dur-base) var(--ease-spring);
  pointer-events: none;
}

.theme-btn {
  position: relative;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 28px;
  height: 26px;
  padding: 0;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  transition: color var(--dur-fast) ease;
}

.theme-btn[aria-pressed='true'] {
  color: var(--accent-strong);
}

.login-link {
  padding: 7px 10px;
  border-radius: 8px;
  font-weight: 600;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.login-link:hover {
  background: var(--subtle);
}

.account .register-link {
  min-height: 34px;
  padding: 6px 14px;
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
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid transparent;
  transition: background-color var(--dur-fast) ease, border-color var(--dur-fast) ease;
}

.menu > summary::-webkit-details-marker {
  display: none;
}

.menu > summary:hover,
.menu[open] > summary {
  background: var(--subtle);
  border-color: var(--line);
}

.admin-trigger {
  color: var(--ink);
  font-weight: 600;
}

.menu .whoami {
  color: var(--ink);
  font-weight: 650;
  padding-inline: 5px 9px;
}

.avatar-badge {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-size: 0.75rem;
  font-weight: 800;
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
  color: var(--accent-strong);
}

.menu-panel {
  position: absolute;
  right: 0;
  top: calc(100% + 8px);
  display: flex;
  flex-direction: column;
  gap: 2px;
  z-index: 30;
  min-width: 162px;
  padding: 6px;
  border: 1px solid var(--line);
  border-radius: 12px;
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
  padding: 8px 11px;
  border-radius: 8px;
  text-align: left;
  color: var(--ink);
  text-decoration: none;
  font-size: 0.875rem;
  font-weight: 500;
  background: transparent;
  border: 0;
  cursor: pointer;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease, transform var(--dur-fast) ease;
}

.menu-panel a:hover,
.menu-panel .logout:hover {
  background: var(--subtle);
  color: var(--accent-strong);
}

.menu-panel .logout {
  margin-top: 2px;
  border-top: 1px solid var(--line);
  border-radius: 0 0 8px 8px;
  padding-top: 10px;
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
    grid-template-columns: auto minmax(0, 1fr) auto;
    gap: clamp(18px, 4vw, 48px);
    padding-block: 0;
    min-height: 64px;
  }

  .links {
    grid-area: 1 / 2;
    align-self: stretch;
  }

  .account {
    grid-area: 1 / 3;
    gap: 12px;
  }
}

@media (max-width: 420px) {
  .brand-text {
    font-size: 0.95rem;
  }

  .theme-switcher {
    grid-template-columns: repeat(3, 24px);
  }

  .theme-thumb,
  .theme-btn {
    width: 24px;
    height: 24px;
  }
}
</style>
