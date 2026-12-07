// @vitest-environment jsdom
/** 后台布局：展示全部 6 个侧栏入口、详情子路由高亮与返回前台链接。 */

import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import AdminLayout from '@/layouts/AdminLayout.vue'
import { useAuthStore } from '@/stores/auth'

async function mountLayout(initialPath: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useAuthStore()
  store.user = {
    id: '1',
    username: 'ojadmin',
    nickname: 'OJ 管理员',
    role: 'admin',
    status: 'active',
    created_at: '2026-12-01T00:00:00.000Z',
  }
  store.sessionStatus = 'authenticated'

  const stub = { template: '<div class="child-view" />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: stub },
      {
        path: '/admin',
        component: AdminLayout,
        children: [
          { path: 'problems', component: stub },
          { path: 'problems/:id', component: stub },
          { path: 'problem-lists', component: stub },
          { path: 'contests', component: stub },
          { path: 'contests/:id', component: stub },
          { path: 'users', component: stub },
          { path: 'ops', component: stub },
          { path: 'settings', component: stub },
        ],
      },
    ],
  })
  await router.push(initialPath)
  await router.isReady()
  const wrapper = mount(
    { template: '<router-view />' },
    {
      global: {
        plugins: [pinia, router],
      },
    },
  )
  await flushPromises()
  return wrapper
}

describe('AdminLayout', () => {
  it('渲染 6 个管理导航入口并正确高亮详情子路由，同时包含返回前台链接', async () => {
    const wrapper = await mountLayout('/admin/problems/12')
    try {
      const navLinks = wrapper.findAll('.admin-nav a.nav-item')
      expect(navLinks.map((a) => a.text())).toEqual([
        '题目管理',
        '精选题单',
        '比赛管理',
        '用户管理',
        '运维概览',
        '系统设置',
      ])
      expect(navLinks[0]!.classes()).toContain('is-active')
      expect(navLinks[0]!.attributes('aria-current')).toBe('page')
      expect(navLinks[1]!.classes()).not.toContain('is-active')

      const backLink = wrapper.get('a.back-link--desktop')
      expect(backLink.text()).toContain('返回前台')
      expect(backLink.attributes('href')).toBe('/')
    } finally {
      wrapper.unmount()
    }
  })
})
