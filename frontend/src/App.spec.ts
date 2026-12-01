// @vitest-environment jsdom

import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import App from './App.vue'
import { ApiError } from './api/http'
import { getMe } from './api/auth'
import { useAuthStore } from './stores/auth'

vi.mock('./api/auth', () => ({ getMe: vi.fn() }))

it('返回缓存的个人页时，已退出的会话会清空顶栏状态并转到登录页', async () => {
  const pinia = createPinia()
  const store = useAuthStore(pinia)
  store.user = {
    id: '1',
    username: 'alice',
    nickname: 'Alice',
    role: 'user',
    status: 'active',
    created_at: '2026-11-06T00:00:00.000Z',
  }
  store.sessionStatus = 'authenticated'
  store.csrfToken = 'old-session-csrf'
  vi.mocked(getMe).mockRejectedValueOnce(new ApiError({
    code: 'AUTH_REQUIRED',
    message: '请登录',
  }, 401))
  const component = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/profile', name: 'profile', meta: { requiresAuth: true }, component },
      { path: '/login', name: 'login', component },
    ],
  })
  await router.push('/profile')
  const wrapper = mount(App, { global: { plugins: [pinia, router], stubs: { AppNav: true } } })
  try {
    window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: false }))
    expect(getMe).not.toHaveBeenCalled()
    window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
    await flushPromises()
    expect(store.isAuthenticated).toBe(false)
    expect(store.csrfToken).toBeNull()
    expect(router.currentRoute.value.fullPath).toBe('/login?next=/profile')
  } finally {
    wrapper.unmount()
  }
})
