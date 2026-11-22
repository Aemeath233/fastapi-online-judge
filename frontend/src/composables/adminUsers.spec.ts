import { flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { AdminUser } from '@/api/adminUsers'
import { useAdminUsers } from '@/composables/adminUsers'
import { useAuthStore } from '@/stores/auth'

const mocks = vi.hoisted(() => ({
  list: vi.fn(),
  disable: vi.fn(),
  enable: vi.fn(),
  issue: vi.fn(),
  confirm: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
}))

vi.mock('@/api/adminUsers', () => ({
  listAdminUsers: mocks.list,
  disableUser: mocks.disable,
  enableUser: mocks.enable,
  issueResetCredentials: mocks.issue,
}))

vi.mock('element-plus', () => ({
  ElMessage: {
    success: mocks.success,
    error: mocks.error,
    info: mocks.info,
  },
  ElMessageBox: { confirm: mocks.confirm },
}))

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function user(overrides: Partial<AdminUser> = {}): AdminUser {
  return {
    id: '2',
    username: 'bob',
    nickname: 'Bob',
    role: 'user',
    status: 'active',
    created_at: '2026-11-22T00:00:00.000Z',
    ...overrides,
  }
}

function page(items: AdminUser[], pageNo = 1) {
  return { items, page: pageNo, page_size: 20, total: items.length }
}

beforeEach(() => {
  setActivePinia(createPinia())
  const store = useAuthStore()
  store.user = {
    id: '1',
    username: 'root',
    nickname: 'Root',
    role: 'admin',
    status: 'active',
    created_at: '2026-11-22T00:00:00.000Z',
  }
  store.csrfToken = 'csrf-1'
  store.sessionStatus = 'authenticated'
  vi.clearAllMocks()
  mocks.confirm.mockResolvedValue('confirm')
})

describe('useAdminUsers 列表查询', () => {
  it('翻页并发时只让最新响应更新列表', async () => {
    const first = deferred<ReturnType<typeof page>>()
    const second = deferred<ReturnType<typeof page>>()
    mocks.list.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const view = useAdminUsers()

    view.filters.page = 1
    const firstLoad = view.load()
    view.filters.page = 2
    const secondLoad = view.load()

    second.resolve(page([user({ id: '3', username: 'new-page' })], 2))
    await secondLoad
    expect(view.items.value[0].username).toBe('new-page')
    expect(view.loading.value).toBe(false)

    first.resolve(page([user({ id: '2', username: 'old-page' })], 1))
    await firstLoad
    expect(view.items.value[0].username).toBe('new-page')
    expect(view.filters.page).toBe(2)
  })

  it('写成功后的旧列表响应不回退已确认状态', async () => {
    const oldList = deferred<ReturnType<typeof page>>()
    mocks.list.mockReturnValueOnce(oldList.promise)
    mocks.disable.mockResolvedValue({ user_id: '2', status: 'disabled' })
    const view = useAdminUsers()
    view.items.value = [user()]

    const loading = view.load()
    await flushPromises()
    await view.toggleStatus(view.items.value[0])
    expect(view.items.value[0].status).toBe('disabled')

    oldList.resolve(page([user({ status: 'active' })]))
    await loading
    expect(view.items.value[0].status).toBe('disabled')
  })

  it('搜索与清空回到第一页，并传递去除首尾空白的 q', async () => {
    mocks.list.mockResolvedValue(page([]))
    const view = useAdminUsers()
    view.filters.page = 3
    view.filters.q = '  alice  '
    view.search()
    await flushPromises()
    expect(mocks.list).toHaveBeenLastCalledWith({ page: 1, page_size: 20, q: 'alice' })

    view.filters.q = 'bob'
    view.filters.page = 4
    view.clearSearch()
    await flushPromises()
    expect(view.filters.q).toBe('')
    expect(mocks.list).toHaveBeenLastCalledWith({ page: 1, page_size: 20, q: undefined })
  })
})

describe('useAdminUsers 写操作', () => {
  it('同一行提交期间防重复，成功后只更新对应行状态', async () => {
    const pending = deferred<{ user_id: string; status: 'disabled' }>()
    mocks.disable.mockReturnValue(pending.promise)
    const view = useAdminUsers()
    view.items.value = [user(), user({ id: '3', username: 'carol' })]

    const first = view.toggleStatus(view.items.value[0])
    const second = view.toggleStatus(view.items.value[0])
    await flushPromises()
    expect(mocks.disable).toHaveBeenCalledTimes(1)

    pending.resolve({ user_id: '2', status: 'disabled' })
    await Promise.all([first, second])
    expect(view.items.value[0].status).toBe('disabled')
    expect(view.items.value[1].status).toBe('active')
    expect(mocks.success).toHaveBeenCalled()
  })

  it('关闭凭据后迟到响应不再展示旧 token', async () => {
    const pending = deferred<{ token: string; expires_at: string }>()
    mocks.issue.mockReturnValue(pending.promise)
    const view = useAdminUsers()

    const request = view.issueReset(user())
    await flushPromises()
    view.clearCredential()
    pending.resolve({ token: 'late-secret-token', expires_at: '2026-11-23T00:00:00.000Z' })
    await request

    expect(view.credential.value).toBeNull()
    expect(view.credentialVisible.value).toBe(false)
  })

  it('确认弹窗等待期间离页，确认后不再发出写请求', async () => {
    const pending = deferred<string>()
    mocks.confirm.mockReturnValue(pending.promise)
    const view = useAdminUsers()

    const request = view.toggleStatus(user())
    await flushPromises()
    view.deactivate()
    pending.resolve('confirm')
    await request

    expect(mocks.disable).not.toHaveBeenCalled()
    expect(mocks.success).not.toHaveBeenCalled()
  })

  it('写请求已发出后离页，迟到结果不更新页面', async () => {
    const pending = deferred<{ user_id: string; status: 'disabled' }>()
    mocks.disable.mockReturnValue(pending.promise)
    const view = useAdminUsers()
    view.items.value = [user()]

    const request = view.toggleStatus(view.items.value[0])
    await flushPromises()
    expect(mocks.disable).toHaveBeenCalledTimes(1)

    view.deactivate()
    pending.resolve({ user_id: '2', status: 'disabled' })
    await request

    expect(view.items.value[0].status).toBe('active')
    expect(mocks.success).not.toHaveBeenCalled()
  })

  it('发放成功仅展示一次，会话失效后立即清除', async () => {
    mocks.issue.mockResolvedValue({
      token: 'once-secret-token',
      expires_at: '2026-11-23T00:00:00.000Z',
    })
    const view = useAdminUsers()

    await view.issueReset(user())
    expect(view.credential.value?.token).toBe('once-secret-token')
    expect(view.credentialVisible.value).toBe(true)

    view.onSessionChange(false)
    expect(view.credential.value).toBeNull()
    expect(view.credentialVisible.value).toBe(false)
  })
})
