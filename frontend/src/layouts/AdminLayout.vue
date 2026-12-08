<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

import BrandLogo from '@/components/BrandLogo.vue'
import OjIcon, { type OjIconName } from '@/components/OjIcon.vue'
import { avatarInitial, avatarStyle } from '@/composables/avatar'
import { setTheme, siteTheme, type SiteTheme } from '@/composables/theme'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const store = useAuthStore()

const navGroups: Array<{
  title: string
  items: Array<{ label: string; to: string; icon: OjIconName }>
}> = [
  {
    title: '内容与比赛',
    items: [
      { label: '题目管理', to: '/admin/problems', icon: 'book' },
      { label: '精选题单', to: '/admin/problem-lists', icon: 'bookmark' },
      { label: '比赛管理', to: '/admin/contests', icon: 'trophy' },
    ],
  },
  {
    title: '系统与运维',
    items: [
      { label: '用户管理', to: '/admin/users', icon: 'user' },
      { label: '运维概览', to: '/admin/ops', icon: 'terminal' },
      { label: '系统设置', to: '/admin/settings', icon: 'settings' },
    ],
  },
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

const displayName = computed(() => store.user?.nickname || store.user?.username || '管理员')

function isSectionActive(to: string): boolean {
  return route.path === to || route.path.startsWith(`${to}/`)
}
</script>

<template>
  <div class="admin-layout">
    <a href="#admin-main-content" class="skip-link">跳到主内容</a>
    <aside class="admin-sidebar">
      <div class="sidebar-top">
        <div class="sidebar-brand">
          <BrandLogo :size="26" />
          <span class="sidebar-title">管理后台</span>
        </div>
        <div class="sidebar-top-actions">
          <button
            type="button"
            class="theme-toggle theme-toggle--mobile"
            :title="`外观主题：${currentThemeOption.label}（点击切换）`"
            :aria-label="`外观主题：${currentThemeOption.label}`"
            @click="cycleTheme"
          >
            <OjIcon :name="currentThemeOption.icon" :size="16" />
          </button>
          <router-link to="/" class="back-link back-link--mobile">
            <OjIcon name="arrow-left" :size="14" />
            <span>返回前台</span>
          </router-link>
        </div>
      </div>

      <nav class="admin-nav" aria-label="后台导航">
        <div v-for="group in navGroups" :key="group.title" class="nav-group">
          <p class="nav-group-label">{{ group.title }}</p>
          <router-link
            v-for="item in group.items"
            :key="item.to"
            :to="item.to"
            class="nav-item"
            :class="{ 'is-active': isSectionActive(item.to) }"
            :aria-current="isSectionActive(item.to) ? 'page' : undefined"
          >
            <OjIcon :name="item.icon" :size="16" />
            <span>{{ item.label }}</span>
          </router-link>
        </div>
      </nav>

      <div class="sidebar-footer">
        <router-link to="/" class="back-link back-link--desktop">
          <OjIcon name="arrow-left" :size="15" />
          <span>返回前台</span>
        </router-link>

        <div class="footer-user-row">
          <div class="footer-user" :title="displayName">
            <span class="footer-avatar" :style="avatarStyle(store.user?.avatar_color)" aria-hidden="true">
              {{ avatarInitial(displayName) }}
            </span>
            <span class="footer-name">{{ displayName }}</span>
          </div>
          <button
            type="button"
            class="theme-toggle"
            :title="`外观主题：${currentThemeOption.label}（点击切换）`"
            :aria-label="`外观主题：${currentThemeOption.label}`"
            @click="cycleTheme"
          >
            <OjIcon :name="currentThemeOption.icon" :size="16" />
          </button>
        </div>
      </div>
    </aside>

    <main id="admin-main-content" class="admin-content" tabindex="-1">
      <div class="admin-content-inner">
        <router-view v-slot="{ Component, route: childRoute }">
          <Transition name="route-fade" mode="out-in">
            <component :is="Component" v-if="Component" :key="childRoute.path" />
          </Transition>
        </router-view>
      </div>
    </main>
  </div>
</template>

<style scoped>
.admin-layout {
  min-height: 100vh;
  display: flex;
  background: var(--canvas);
}

.skip-link {
  position: absolute;
  left: -9999px;
  top: 8px;
  z-index: 60;
  padding: 6px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink);
  font-size: 0.85rem;
  font-weight: 600;
  text-decoration: none;
}

.skip-link:focus {
  left: 8px;
}

.sidebar-top-actions {
  display: none;
  align-items: center;
  gap: 8px;
}

.admin-sidebar {
  width: 260px;
  flex-shrink: 0;
  position: sticky;
  top: 0;
  height: 100vh;
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--line);
  background: var(--surface);
  overflow-y: auto;
}

.sidebar-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  height: 56px;
  padding: 0 20px;
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}

.sidebar-brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.sidebar-title {
  font-size: 0.95rem;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--ink);
  white-space: nowrap;
}

.admin-nav {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 22px;
  padding: 18px 14px;
}

.nav-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.nav-group-label {
  margin: 0 0 6px;
  padding: 0 12px;
  font-size: 0.78rem;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: var(--muted);
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 10px 14px;
  border-radius: var(--radius-sm);
  color: var(--ink-secondary);
  font-size: 0.9375rem;
  line-height: 1.4;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.nav-item:hover {
  background: var(--subtle);
  color: var(--ink);
}

.nav-item.is-active {
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-weight: 600;
}

.sidebar-footer {
  margin-top: auto;
  padding: 14px;
  border-top: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.back-link {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  padding: 9px 12px;
  border-radius: var(--radius-sm);
  color: var(--ink-secondary);
  font-size: 0.9rem;
  font-weight: 550;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.back-link:hover {
  background: var(--subtle);
  color: var(--ink);
}

.back-link--mobile {
  display: none;
}

.footer-user-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 2px 6px 0;
}

.footer-user {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.footer-avatar {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border-radius: 999px;
  font-size: 0.74rem;
  font-weight: 700;
  flex-shrink: 0;
}

.footer-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.875rem;
  font-weight: 500;
  color: var(--ink-secondary);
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
  flex-shrink: 0;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.theme-toggle:hover {
  background: var(--subtle);
  color: var(--ink);
}

.admin-content {
  flex: 1;
  min-width: 0;
  padding: clamp(24px, 3vw, 36px) clamp(20px, 3.5vw, 44px) 56px;
}

.admin-content:focus {
  outline: none;
}

.admin-content-inner {
  max-width: 1360px;
  margin: 0;
}

@media (max-width: 1200px) and (min-width: 901px) {
  .admin-sidebar {
    width: 240px;
  }
}

@media (max-width: 900px) {
  .admin-layout {
    flex-direction: column;
  }

  .admin-sidebar {
    position: sticky;
    top: 0;
    z-index: 30;
    width: 100%;
    height: auto;
    border-right: 0;
    border-bottom: 1px solid var(--line);
    overflow-y: visible;
  }

  .sidebar-top {
    height: 48px;
    padding: 0 14px;
  }

  .sidebar-top-actions {
    display: flex;
  }

  .back-link--mobile {
    display: inline-flex;
  }

  .back-link--desktop,
  .nav-group-label,
  .sidebar-footer {
    display: none;
  }

  .admin-nav {
    flex-direction: row;
    gap: 4px;
    padding: 6px 10px;
    overflow-x: auto;
    scrollbar-width: none;
  }

  .admin-nav::-webkit-scrollbar {
    display: none;
  }

  .nav-group {
    flex-direction: row;
    gap: 4px;
  }
}
</style>
