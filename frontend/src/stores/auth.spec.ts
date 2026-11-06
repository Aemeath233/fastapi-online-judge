/** R6 回归：initSession 首次 CSRF 失败后必须释放 initPromise，下一次导航真正重试。 */

import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import * as authApi from '@/api/auth'
import type { User } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'

vi.mock('@/api/auth', () => ({
  getCsrf: vi.fn(),
  getMe: vi.fn(),
}))

const csrfOk = { csrf_token: 'csrf-token-1', expires_at: '2026-11-07T00:00:00.000Z' }
const meOk: { user: User } = {
  user: {
    id: '1',
    username: 'alice',
    nickname: 'Alice',
    role: 'user',
    status: 'active',
    created_at: '2026-11-06T00:00:00.000Z',
  },
}

describe('initSession 失败后恢复（initPromise 释放回归）', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('首次 CSRF 网络失败：不抛出、状态回到 uninitialized、不伪造匿名', async () => {
    const store = useAuthStore()
    vi.mocked(authApi.getCsrf).mockRejectedValueOnce(new Error('network down'))

    await expect(store.initSession()).resolves.toBeUndefined()
    expect(store.sessionStatus).toBe('uninitialized')
    expect(store.user).toBeNull()
    expect(authApi.getMe).not.toHaveBeenCalled()
  })

  it('失败后的下一次导航真正重新发起恢复（initPromise 已释放）', async () => {
    const store = useAuthStore()
    vi.mocked(authApi.getCsrf)
      .mockRejectedValueOnce(new Error('network down'))
      .mockResolvedValueOnce(csrfOk)
    vi.mocked(authApi.getMe).mockResolvedValueOnce(meOk)

    await store.initSession() // 首次失败
    expect(store.sessionStatus).toBe('uninitialized')

    // 关键断言：initPromise 泄漏时这里返回已结算的旧 Promise，不会重试，
    // getCsrf 仍为 1 次、getMe 未被调用、状态停在 uninitialized
    await store.initSession()
    expect(authApi.getCsrf).toHaveBeenCalledTimes(2)
    expect(authApi.getMe).toHaveBeenCalledTimes(1)
    expect(store.sessionStatus).toBe('authenticated')
    expect(store.user?.username).toBe('alice')
  })
})
