<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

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
          <span class="sidebar-mark" aria-hidden="true">
            <OjIcon name="code" :size="14" />
          </span>
          <span class="sidebar-title">管理后台</span>
        </div>
        <div class="sidebar-top-actions">
          <div class="theme-group theme-group--mobile" role="group" aria-label="外观主题">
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
              <OjIcon :name="opt.icon" :size="13" />
            </button>
          </div>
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
            <OjIcon :name="item.icon" :size="15" />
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
          <div class="theme-group" role="group" aria-label="外观主题">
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
              <OjIcon :name="opt.icon" :size="13" />
            </button>
          </div>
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
  width: 224px;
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
  padding: 0 16px;
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}

.sidebar-brand {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.sidebar-mark {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: var(--radius-sm);
  background: var(--btn-primary-bg);
  color: var(--on-accent);
  flex-shrink: 0;
}

.sidebar-title {
  font-size: 0.92rem;
  font-weight: 650;
  letter-spacing: -0.015em;
  color: var(--ink);
  white-space: nowrap;
}

.admin-nav {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 14px 10px;
}

.nav-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.nav-group-label {
  margin: 0 0 4px;
  padding: 0 10px;
  font-size: 0.72rem;
  font-weight: 600;
  color: var(--muted);
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 7px 10px;
  border-radius: var(--radius-sm);
  color: var(--muted);
  font-size: 0.875rem;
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
  background: var(--subtle);
  color: var(--ink);
  font-weight: 600;
}

.sidebar-footer {
  margin-top: auto;
  padding: 12px 10px;
  border-top: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.back-link {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 6px 10px;
  border-radius: var(--radius-sm);
  color: var(--ink-secondary);
  font-size: 0.84rem;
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
  gap: 8px;
  min-width: 0;
}

.footer-avatar {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border-radius: var(--radius-sm);
  font-size: 0.75rem;
  font-weight: 700;
  flex-shrink: 0;
}

.footer-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.8rem;
  font-weight: 550;
  color: var(--ink-secondary);
}

.theme-group {
  display: inline-flex;
  gap: 2px;
  padding: 2px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--subtle);
  flex-shrink: 0;
}

.theme-btn {
  display: grid;
  place-items: center;
  width: 24px;
  height: 22px;
  padding: 0;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.theme-btn:hover {
  color: var(--ink);
}

.theme-btn[aria-pressed='true'] {
  background: var(--surface);
  color: var(--ink);
}

.admin-content {
  flex: 1;
  min-width: 0;
  padding: clamp(20px, 3vw, 32px) clamp(16px, 3vw, 36px) 48px;
}

.admin-content:focus {
  outline: none;
}

.admin-content-inner {
  max-width: 1280px;
  margin: 0 auto;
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
