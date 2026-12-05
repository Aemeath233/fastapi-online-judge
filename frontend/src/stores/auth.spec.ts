/** R6 回归：initSession 首次 CSRF 失败后必须释放 initPromise，下一次导航真正重试。 */

import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import * as authApi from '@/api/auth'
import type { UserEnvelope } from '@/api/auth'
import { ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

vi.mock('@/api/auth', () => ({
  getCsrf: vi.fn(),
  getMe: vi.fn(),
}))

const csrfOk = { csrf_token: 'csrf-token-1', expires_at: '2026-11-07T00:00:00.000Z', user_id: '1', session_binding: 'one' }
const meOk: UserEnvelope = {
  session_binding: 'one',
  user: {
    id: '1',
    username: 'alice',
    nickname: 'Alice',
    role: 'user',
    status: 'active',
    created_at: '2026-11-06T00:00:00.000Z',
  },
}

afterEach(() => {
  vi.unstubAllGlobals()
})

it('旧标签页校验返回的 401 不清除随后切换的会话', async () => {
  setActivePinia(createPinia())
  const store = useAuthStore()
  vi.mocked(authApi.getMe).mockClear()
  let reject!: (error: unknown) => void
  vi.mocked(authApi.getMe).mockReturnValueOnce(new Promise((_, fail) => {
    reject = fail
  }))
  const request = store.refreshSession()
  const concurrent = store.refreshSession()
  expect(authApi.getMe).toHaveBeenCalledOnce()
  store.expireSession()
  store.user = meOk.user
  store.sessionStatus = 'authenticated'
  reject(new ApiError({ code: 'AUTH_REQUIRED', message: '请登录' }, 401))
  await Promise.all([request, concurrent])
  expect(store.user?.id).toBe(meOk.user.id)
  expect(store.sessionStatus).toBe('authenticated')
})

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

describe('一次性凭据重置后的会话清理', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('携带 CSRF 提交 token 与新密码，204 后清空用户、CSRF 与在途状态', async () => {
    const store = useAuthStore()
    store.user = meOk.user
    store.sessionStatus = 'authenticated'
    store.csrfToken = 'csrf-reset-1'
    const fetchMock = vi.fn().mockResolvedValue({ status: 204 })
    vi.stubGlobal('fetch', fetchMock)

    await store.resetPassword('t'.repeat(16), 'brand-new-pass')

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/api/v1/auth/reset-password/complete')
    expect(init.method).toBe('POST')
    expect((init.headers as Record<string, string>)['X-CSRF-Token']).toBe('csrf-reset-1')
    expect(JSON.parse(String(init.body))).toEqual({
      token: 't'.repeat(16),
      new_password: 'brand-new-pass',
    })
    expect(store.user).toBeNull()
    expect(store.csrfToken).toBeNull()
    expect(store.sessionStatus).toBe('anonymous')
  })
})
