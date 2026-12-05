// @vitest-environment jsdom
/** A13R R1：会话版本绑定昵称、改密与退出，旧响应不得写回新账号。 */

import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import * as authApi from '@/api/auth'
import type { CsrfResponse, User } from '@/api/auth'
import { setUnauthorizedHandler } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

vi.mock('@/api/auth', () => ({
  getCsrf: vi.fn(),
  getMe: vi.fn(),
}))

const ALICE: User = {
  id: '1',
  username: 'alice',
  nickname: 'Alice',
  role: 'user',
  status: 'active',
  created_at: '2026-11-23T00:00:00.000Z',
}
const BOB: User = {
  id: '2',
  username: 'bob',
  nickname: 'Bob',
  role: 'user',
  status: 'active',
  created_at: '2026-11-23T00:00:00.000Z',
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function response(status: number, body: unknown = null): Response {
  return {
    status,
    ok: status >= 200 && status < 300,
    text: async () => (body === null ? '' : JSON.stringify(body)),
  } as Response
}

function errorBody(code: string, message: string) {
  return { code, message, details: null, request_id: null }
}

let fetchMock: ReturnType<typeof vi.fn>
let unauthorized: ReturnType<typeof vi.fn>

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
  fetchMock = vi.fn()
  vi.stubGlobal('fetch', fetchMock)
  unauthorized = vi.fn()
  setUnauthorizedHandler(unauthorized as unknown as Parameters<typeof setUnauthorizedHandler>[0])
  vi.mocked(authApi.getCsrf).mockResolvedValue({
    csrf_token: 'csrf-A',
    user_id: ALICE.id,
    session_binding: 'alice-session',
    expires_at: '2026-11-23T01:00:00.000Z',
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  setUnauthorizedHandler(null)
})

function authenticatedStore() {
  const store = useAuthStore()
  store.user = ALICE
  store.sessionStatus = 'authenticated'
  store.csrfToken = 'csrf-A'
  return store
}

describe('账号切换后的迟到资料保存', () => {
  it('旧昵称 200 不覆盖新账号', async () => {
    let resolvePatch!: (value: Response) => void
    fetchMock.mockImplementation((url: string) => {
      if (url.includes('/users/me')) {
        return new Promise<Response>((resolve) => (resolvePatch = resolve))
      }
      if (url.includes('/auth/login')) return Promise.resolve(response(200, { user: BOB, session_binding: 'bob-session' }))
      return Promise.resolve(response(200, {}))
    })
    const store = authenticatedStore()
    const pending = store.updateNickname('Alice-2')
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))

    await store.login('bob', 'password')
    expect(store.user?.id).toBe('2')

    resolvePatch(response(200, { user: { ...ALICE, nickname: 'Alice-2' } }))
    await expect(pending).resolves.toBeNull()
    expect(store.user?.id).toBe('2')
    expect(store.user?.nickname).toBe('Bob')
  })

  it('旧 401 不注销新账号且不触发全局处理器', async () => {
    let resolvePatch!: (value: Response) => void
    fetchMock.mockImplementation((url: string) => {
      if (url.includes('/users/me')) {
        return new Promise<Response>((resolve) => (resolvePatch = resolve))
      }
      if (url.includes('/auth/login')) return Promise.resolve(response(200, { user: BOB, session_binding: 'bob-session' }))
      return Promise.resolve(response(200, {}))
    })
    const store = authenticatedStore()
    const pending = store.updateNickname('Alice-2')
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    await store.login('bob', 'password')
    resolvePatch(response(401, errorBody('AUTH_REQUIRED', '登录已失效')))
    await expect(pending).resolves.toBeNull()
    expect(store.user?.id).toBe('2')
    expect(store.sessionStatus).toBe('authenticated')
    expect(unauthorized).not.toHaveBeenCalled()
  })
})

describe('当前会话的保存正反向', () => {
  it('当前保存成功更新昵称', async () => {
    fetchMock.mockResolvedValue(response(200, { user: { ...ALICE, nickname: 'Alice-2' } }))
    const store = authenticatedStore()
    const result = await store.updateNickname('Alice-2')
    expect(result?.user.nickname).toBe('Alice-2')
    expect(store.user?.nickname).toBe('Alice-2')
  })

  it('当前 401 清空登录态', async () => {
    fetchMock.mockResolvedValue(response(401, errorBody('SESSION_EXPIRED', '会话已过期')))
    const store = authenticatedStore()
    await expect(store.updateNickname('Alice-2')).resolves.toBeNull()
    expect(store.user).toBeNull()
    expect(store.sessionStatus).toBe('anonymous')
  })
})

describe('CSRF 刷新与旧 finally', () => {
  it('换号后旧 403 不刷新令牌也不重发', async () => {
    const refresh = deferred<CsrfResponse>()
    vi.mocked(authApi.getCsrf)
      .mockResolvedValueOnce({ csrf_token: 'csrf-A', user_id: ALICE.id, session_binding: 'alice-session', expires_at: '2026-11-23T01:00:00.000Z' })
      .mockReturnValueOnce(refresh.promise)
    vi.mocked(authApi.getCsrf).mockClear()
    fetchMock.mockResolvedValueOnce(response(403, errorBody('CSRF_TOKEN_INVALID', '令牌失效')))
    const store = authenticatedStore()
    store.csrfToken = null
    const pending = store.updateNickname('Alice-2')
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    await vi.waitFor(() => expect(authApi.getCsrf).toHaveBeenCalledTimes(2))

    store.user = BOB
    refresh.resolve({ csrf_token: 'csrf-B', user_id: BOB.id, session_binding: 'bob-session', expires_at: '2026-11-23T01:00:00.000Z' })
    await expect(pending).resolves.toBeNull()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(store.user?.id).toBe('2')
  })

  it('旧 Promise 的 finally 不释放新会话的在途 CSRF', async () => {
    const first = deferred<CsrfResponse>()
    const second = deferred<CsrfResponse>()
    vi.mocked(authApi.getCsrf)
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise)
    const store = authenticatedStore()
    store.csrfToken = null
    const firstPromise = expect(store.ensureCsrf()).rejects.toThrow()
    store.expireSession()
    const secondPromise = store.ensureCsrf()
    first.resolve({ csrf_token: 'csrf-old', user_id: ALICE.id, session_binding: 'alice-session', expires_at: '2026-11-23T01:00:00.000Z' })
    await Promise.resolve()
    const thirdPromise = store.ensureCsrf()
    // async 函数每层会包装 Promise，不能用对象身份断言；关键是没有发起第三次请求
    expect(authApi.getCsrf).toHaveBeenCalledTimes(2)
    second.resolve({ csrf_token: 'csrf-new', user_id: null, session_binding: 'anonymous', expires_at: '2026-11-23T01:00:00.000Z' })
    await firstPromise
    await secondPromise
    await expect(thirdPromise).resolves.toBe('csrf-new')
    expect(store.csrfToken).toBe('csrf-new')
  })
})

describe('改密与退出的迟到结果', () => {
  it('旧退出成功不清理新账号', async () => {
    let resolveLogout!: (value: Response) => void
    fetchMock.mockImplementation(
      () => new Promise<Response>((resolve) => (resolveLogout = resolve)),
    )
    const store = authenticatedStore()
    const pending = store.logout()
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    store.user = BOB
    resolveLogout(response(204))
    await expect(pending).resolves.toBe(false)
    expect(store.user?.id).toBe('2')
  })

  it('旧改密成功不清理新账号', async () => {
    let resolveChange!: (value: Response) => void
    fetchMock.mockImplementation(
      () => new Promise<Response>((resolve) => (resolveChange = resolve)),
    )
    const store = authenticatedStore()
    const pending = store.changePassword('old-password', 'new-password')
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    store.user = BOB
    resolveChange(response(204))
    await expect(pending).resolves.toBe(false)
    expect(store.user?.id).toBe('2')
  })
})

describe('同号重登与当前会话正向路径', () => {
  it('同账号重新登录后旧资料响应仍作废', async () => {
    let resolvePatch!: (value: Response) => void
    fetchMock.mockImplementation((url: string) => {
      if (url.includes('/users/me')) {
        return new Promise<Response>((resolve) => (resolvePatch = resolve))
      }
      if (url.includes('/auth/login')) return Promise.resolve(response(200, { user: ALICE, session_binding: 'alice-next' }))
      return Promise.resolve(response(200, {}))
    })
    const store = authenticatedStore()
    const pending = store.updateNickname('Alice-old')
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    await store.login('alice', 'password')
    resolvePatch(response(200, { user: { ...ALICE, nickname: 'Alice-old' } }))
    await expect(pending).resolves.toBeNull()
    expect(store.user?.id).toBe('1')
    expect(store.user?.nickname).toBe('Alice')
  })

  it('正常退出清空当前会话', async () => {
    fetchMock.mockResolvedValue(response(204))
    const store = authenticatedStore()
    await expect(store.logout()).resolves.toBe(true)
    expect(store.user).toBeNull()
    expect(store.sessionStatus).toBe('anonymous')
  })

  it('正常改密清空当前会话', async () => {
    fetchMock.mockResolvedValue(response(204))
    const store = authenticatedStore()
    await expect(store.changePassword('old-password', 'new-password')).resolves.toBe(true)
    expect(store.user).toBeNull()
    expect(store.sessionStatus).toBe('anonymous')
  })

  it('当前会话 CSRF 失效只刷新并重试一次', async () => {
    vi.mocked(authApi.getCsrf)
      .mockResolvedValueOnce({ csrf_token: 'csrf-1', user_id: ALICE.id, session_binding: 'alice-session', expires_at: '2026-11-23T01:00:00.000Z' })
      .mockResolvedValueOnce({ csrf_token: 'csrf-2', user_id: ALICE.id, session_binding: 'alice-session', expires_at: '2026-11-23T01:00:00.000Z' })
    fetchMock
      .mockResolvedValueOnce(response(403, errorBody('CSRF_TOKEN_INVALID', '令牌失效')))
      .mockResolvedValueOnce(response(200, { user: { ...ALICE, nickname: 'Alice-2' } }))
    const store = authenticatedStore()
    store.csrfToken = null
    const result = await store.updateNickname('Alice-2')
    expect(result?.user.nickname).toBe('Alice-2')
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(authApi.getCsrf).toHaveBeenCalledTimes(2)
  })

  it('旧退出或改密的迟到 401 不影响新账号', async () => {
    for (const action of ['logout', 'change'] as const) {
      let resolveRequest!: (value: Response) => void
      fetchMock.mockImplementation(
        () => new Promise<Response>((resolve) => (resolveRequest = resolve)),
      )
      const store = authenticatedStore()
      const pending =
        action === 'logout'
          ? store.logout()
          : store.changePassword('old-password', 'new-password')
      await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
      store.user = BOB
      resolveRequest(response(401, errorBody('AUTH_REQUIRED', '登录已失效')))
      await expect(pending).resolves.toBe(false)
      expect(store.user?.id).toBe('2')
      expect(unauthorized).not.toHaveBeenCalled()
    }
  })
})

it.each([BOB, ALICE])('旧写操作遇到另一个 Cookie 会话时不会重发（$username）', async (account) => {
  const store = authenticatedStore()
  vi.mocked(authApi.getMe).mockResolvedValueOnce({ user: ALICE, session_binding: 'alice-session' })
  await store.refreshSession()
  await store.ensureCsrf()
  fetchMock.mockResolvedValueOnce(response(403, errorBody('CSRF_TOKEN_INVALID', '令牌失效')))
  vi.mocked(authApi.getCsrf).mockResolvedValueOnce({
    csrf_token: 'other-token', expires_at: '2026-11-23T01:00:00.000Z',
    user_id: account.id, session_binding: 'other-session',
  })
  vi.mocked(authApi.getMe).mockResolvedValueOnce({ user: account, session_binding: 'other-session' })
  await expect(store.updateNickname('属于旧会话')).resolves.toBeNull()
  expect(fetchMock).toHaveBeenCalledOnce()
  expect(store.user?.id).toBe(account.id)
  expect(store.csrfToken).toBeNull()
})

it('跨标签通知立即作废旧 GET 和旧令牌，重新读取 Cookie 身份', async () => {
  const store = authenticatedStore()
  const previous = store.sessionGeneration
  const me = deferred<authApi.UserEnvelope>()
  vi.mocked(authApi.getMe).mockReturnValueOnce(me.promise)
  const refreshed = store.syncExternalSession()
  expect(store.sessionGeneration).toBeGreaterThan(previous)
  expect(store.user).toBeNull()
  expect(store.csrfToken).toBeNull()
  me.resolve({ user: BOB, session_binding: 'bob-session' })
  await refreshed
  expect(store.user?.id).toBe(BOB.id)
})

it('匿名界面不能借用正在恢复的已登录会话令牌写入', async () => {
  const store = useAuthStore()
  const csrf = deferred<CsrfResponse>()
  const me = deferred<authApi.UserEnvelope>()
  vi.mocked(authApi.getCsrf).mockReturnValueOnce(csrf.promise)
  vi.mocked(authApi.getMe).mockReturnValueOnce(me.promise)
  const initializing = store.initSession()
  const write = vi.fn(async () => 'sent')
  const rejected = expect(store.write(write)).rejects.toThrow()
  csrf.resolve({
    csrf_token: 'already-authenticated', expires_at: '2026-11-23T01:00:00.000Z',
    user_id: ALICE.id, session_binding: 'alice-session',
  })
  await rejected
  expect(write).not.toHaveBeenCalled()
  me.resolve({ user: ALICE, session_binding: 'alice-session' })
  await initializing
  expect(store.user?.id).toBe(ALICE.id)
})
