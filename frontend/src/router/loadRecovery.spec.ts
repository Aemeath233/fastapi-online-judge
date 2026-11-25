import { expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { installRouteLoadRecovery } from './loadRecovery'

const page = { render: () => null }
const missingChunk = new TypeError('Failed to fetch dynamically imported module: /assets/old.js')

function fixture(
  storage = new Map<string, string>(),
  href = 'http://testserver/',
  error = missingChunk,
) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: page },
      { path: '/settings', component: async () => { throw error } },
    ],
  })
  const assign = vi.fn()
  const notify = vi.fn()
  installRouteLoadRecovery(router, notify, {
    location: { href, assign },
    sessionStorage: {
      getItem: (key) => storage.get(key) ?? null,
      setItem: (key, value) => { storage.set(key, value) },
      removeItem: (key) => { storage.delete(key) },
    },
  })
  return { router, assign, notify }
}

it('缺失分包时重新打开目标页面并保留查询和锚点', async () => {
  const { router, assign, notify } = fixture()
  await router.push('/')
  await expect(router.push('/settings?tab=mail#account')).rejects.toBe(missingChunk)
  expect(assign).toHaveBeenCalledExactlyOnceWith('http://testserver/settings?tab=mail#account')
  expect(notify).not.toHaveBeenCalled()
})

it('完整加载后仍失败时显示提示，避免持续重新加载', async () => {
  const storage = new Map<string, string>()
  const first = fixture(storage)
  await expect(first.router.push('/settings')).rejects.toBe(missingChunk)
  const next = fixture(storage, 'http://testserver/settings')
  await expect(next.router.push('/settings')).rejects.toBe(missingChunk)
  expect(next.assign).not.toHaveBeenCalled()
  expect(next.notify).toHaveBeenCalledExactlyOnceWith('页面资源加载失败，请检查网络或手动刷新后重试。')
})

it('应用异常显示提示，保留当前页面', async () => {
  const error = new Error('application error')
  const { router, assign, notify } = fixture(new Map(), 'http://testserver/', error)
  await expect(router.push('/settings')).rejects.toBe(error)
  expect(assign).not.toHaveBeenCalled()
  expect(notify).toHaveBeenCalledExactlyOnceWith('页面打开失败，请稍后重试。')
})
