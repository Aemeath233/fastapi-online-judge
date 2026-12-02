// @vitest-environment jsdom
/** A11：题库练习状态筛选、已提交筛选复用与身份切换的迟到响应隔离。 */

import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import ProblemsView from '@/views/ProblemsView.vue'
import { ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const mocks = vi.hoisted(() => ({
  getTags: vi.fn(),
  listProblems: vi.fn(),
}))

vi.mock('@/api/problems', async () => {
  const actual = await vi.importActual<typeof import('@/api/problems')>('@/api/problems')
  return { ...actual, getTags: mocks.getTags, listProblems: mocks.listProblems }
})

const ElSelectStub = defineComponent({
  name: 'ElSelect',
  props: { modelValue: { default: null } },
  emits: ['update:modelValue'],
  template: '<div class="select" :data-value="String(modelValue)"><slot /></div>',
})

const ElOptionStub = defineComponent({
  props: { label: String, value: { default: null } },
  template: '<div class="option">{{ label }}</div>',
})

const ElInputStub = defineComponent({
  props: { modelValue: { type: String, default: '' } },
  emits: ['update:modelValue'],
  template:
    '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
})

const ElButtonStub = defineComponent({
  emits: ['click'],
  template: '<button @click="$emit(\'click\')"><slot /></button>',
})

const ElAlertStub = defineComponent({
  props: { title: String },
  template: '<div class="alert">{{ title }}<slot /></div>',
})

const ElPaginationStub = defineComponent({
  name: 'ElPagination',
  props: { currentPage: Number, pageSize: Number, total: Number },
  emits: ['current-change', 'size-change'],
  template: '<div class="pagination"></div>',
})

const userAlice = {
  id: '1',
  username: 'alice',
  nickname: 'Alice',
  role: 'user' as const,
  status: 'active' as const,
  created_at: '2026-11-22T00:00:00.000Z',
}

const userBob = {
  id: '2',
  username: 'bob',
  nickname: 'Bob',
  role: 'user' as const,
  status: 'active' as const,
  created_at: '2026-11-22T00:00:00.000Z',
}

function item(id: number, title: string, status: 'solved' | 'attempted' | 'unattempted' | null) {
  return {
    id: String(id),
    slug: `slug-${id}`,
    title,
    difficulty: 'easy' as const,
    tags: [],
    accepted_count: 2,
    submission_count: 4,
    my_practice_status: status,
  }
}

function pageOf(items: ReturnType<typeof item>[], total = items.length, page = 1) {
  return { items, page, page_size: 20, total }
}

function lastParams(): Record<string, unknown> {
  return (mocks.listProblems.mock.calls.at(-1)?.[0] ?? {}) as Record<string, unknown>
}

function columnLabels(): string[] {
  return wrapper!.findAll('th').map((column) => column.text())
}

let wrapper: ReturnType<typeof mount> | null = null

async function mountView(user: typeof userAlice | null = null, path = '/') {
  const pinia = createPinia()
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: ProblemsView }],
  })
  await router.push(path)
  setActivePinia(pinia)
  const store = useAuthStore()
  store.user = user
  store.sessionStatus = user ? 'authenticated' : 'anonymous'
  wrapper = mount(ProblemsView, {
    global: {
      plugins: [pinia, router],
      stubs: {
        'el-select': ElSelectStub,
        'el-option': ElOptionStub,
        'el-input': ElInputStub,
        'el-button': ElButtonStub,
        'el-alert': ElAlertStub,
        'el-pagination': ElPaginationStub,
        RouterLink: { template: '<a><slot /></a>' },
      },
      directives: { loading: {} },
    },
  })
  return { view: wrapper, store, router }
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function clickButton(text: string) {
  const button = wrapper!
    .findAll('button')
    .find((candidate) => candidate.text() === text)
  expect(button, `button ${text}`).toBeTruthy()
  if (text === '搜索') return wrapper!.get('form').trigger('submit')
  return button!.trigger('click')
}

beforeEach(() => {
  mocks.getTags.mockResolvedValue({ items: [{ id: '12', name: '入门' }] })
  mocks.listProblems.mockResolvedValue(pageOf([item(1, 'A+B', 'solved')]))
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.clearAllMocks()
})

describe('ProblemsView 练习进度（A11）', () => {
  it('登录用户展示练习状态列与筛选，标签 ID 按字符串透传', async () => {
    await mountView(userAlice)
    await flushPromises()

    expect(lastParams().practice_status ?? undefined).toBeUndefined()
    expect(columnLabels()).toContain('练习状态')
    expect(wrapper!.text()).toContain('已通过')

    const selects = wrapper!.findAllComponents(ElSelectStub)
    // 难度、标签、练习状态
    expect(selects).toHaveLength(3)
    selects[1].vm.$emit('update:modelValue', '12')
    selects[2].vm.$emit('update:modelValue', 'solved')
    await flushPromises()
    await clickButton('搜索')
    await flushPromises()

    expect(lastParams()).toMatchObject({ tag: '12', practice_status: 'solved', page: 1 })
    // 401 由页面按请求有效性处理，不提前触发全局会话清理（A11R）
    expect(mocks.listProblems.mock.calls.at(-1)?.[1]).toEqual({
      notifyUnauthorized: false,
      signal: expect.any(AbortSignal),
    })
  })

  it('提交筛选后回到第 1 页；翻页与失败重试沿用已提交筛选', async () => {
    await mountView(userAlice)
    await flushPromises()

    const pagination = wrapper!.findComponent(ElPaginationStub)
    pagination.vm.$emit('current-change', 2)
    await flushPromises()
    expect(lastParams().page).toBe(2)

    const selects = wrapper!.findAllComponents(ElSelectStub)
    selects[2].vm.$emit('update:modelValue', 'attempted')
    await flushPromises()
    await clickButton('搜索')
    await flushPromises()
    expect(lastParams()).toMatchObject({ practice_status: 'attempted', page: 1 })

    pagination.vm.$emit('current-change', 2)
    await flushPromises()
    mocks.listProblems.mockRejectedValueOnce(new Error('boom'))
    pagination.vm.$emit('current-change', 3)
    await flushPromises()
    expect(wrapper!.find('.alert').exists()).toBe(true)

    mocks.listProblems.mockResolvedValueOnce(pageOf([], 0, 3))
    await clickButton('重试')
    await flushPromises()
    expect(lastParams()).toMatchObject({ practice_status: 'attempted', page: 3 })
    expect(wrapper!.find('.alert').exists()).toBe(false)
  })

  it('身份切换立即清空旧列表与个人筛选，迟到响应不得覆盖', async () => {
    const alicePage = deferred<ReturnType<typeof pageOf>>()
    const bobPage = deferred<ReturnType<typeof pageOf>>()
    mocks.listProblems
      .mockReset()
      .mockReturnValueOnce(alicePage.promise)
      .mockReturnValueOnce(bobPage.promise)

    const { store } = await mountView(userAlice)
    await flushPromises()
    expect(lastParams().practice_status ?? undefined).toBeUndefined()

    store.user = userBob
    await flushPromises()
    expect(lastParams().practice_status ?? undefined).toBeUndefined()

    bobPage.resolve(pageOf([item(2, 'Bob 视角题', 'unattempted')]))
    await flushPromises()
    expect(wrapper!.text()).toContain('Bob 视角题')

    // 旧账号的迟到响应不得覆盖新列表
    alicePage.resolve(pageOf([item(1, 'Alice 视角题', 'solved')]))
    await flushPromises()
    expect(wrapper!.text()).toContain('Bob 视角题')
    expect(wrapper!.text()).not.toContain('Alice 视角题')
  })

  it('匿名访客不显示练习状态列与筛选，请求不携带 practice_status', async () => {
    await mountView(null)
    await flushPromises()

    expect(lastParams().practice_status ?? undefined).toBeUndefined()
    expect(columnLabels()).not.toContain('练习状态')
    expect(wrapper!.findAllComponents(ElSelectStub)).toHaveLength(2)
    expect(wrapper!.findComponent(ElPaginationStub).props('total')).toBe(1)
  })

  it('退出登录后清除本人筛选并按公开列表重载', async () => {
    const { store } = await mountView(userAlice)
    await flushPromises()

    const selects = wrapper!.findAllComponents(ElSelectStub)
    selects[2].vm.$emit('update:modelValue', 'solved')
    await flushPromises()
    await clickButton('搜索')
    await flushPromises()
    expect(lastParams().practice_status).toBe('solved')

    store.user = null
    await flushPromises()
    expect(lastParams().practice_status ?? undefined).toBeUndefined()
    expect(wrapper!.findAllComponents(ElSelectStub)).toHaveLength(2)
  })

  it('当前有效列表请求收到会话失效后清空登录态并回到公开列表', async () => {
    const { store } = await mountView(userAlice)
    await flushPromises()

    const selects = wrapper!.findAllComponents(ElSelectStub)
    selects[2].vm.$emit('update:modelValue', 'solved')
    await flushPromises()
    await clickButton('搜索')
    await flushPromises()
    expect(lastParams().practice_status).toBe('solved')

    mocks.listProblems.mockRejectedValueOnce(
      new ApiError({ code: 'SESSION_EXPIRED', message: '会话已过期或已撤销' }, 401),
    )
    await clickButton('搜索')
    await flushPromises()
    await flushPromises()

    expect(store.user).toBeNull()
    expect(store.sessionStatus).toBe('anonymous')
    expect(lastParams().practice_status ?? undefined).toBeUndefined()
    expect(wrapper!.find('.alert').exists()).toBe(false)
    expect(wrapper!.findAllComponents(ElSelectStub)).toHaveLength(2)
  })

  it('旧账号迟到的 401 不清空新账号', async () => {
    const alicePage = deferred<ReturnType<typeof pageOf>>()
    const bobPage = deferred<ReturnType<typeof pageOf>>()
    mocks.listProblems
      .mockReset()
      .mockReturnValueOnce(alicePage.promise)
      .mockReturnValueOnce(bobPage.promise)

    const { store } = await mountView(userAlice)
    await flushPromises()

    store.user = userBob
    await flushPromises()
    bobPage.resolve(pageOf([item(2, 'Bob 视角题', 'unattempted')]))
    await flushPromises()

    alicePage.reject(new ApiError({ code: 'SESSION_EXPIRED', message: '会话已过期' }, 401))
    await flushPromises()

    expect(store.user).toEqual(userBob)
    expect(store.sessionStatus).toBe('authenticated')
    expect(wrapper!.text()).toContain('Bob 视角题')
    expect(wrapper!.find('.alert').exists()).toBe(false)
  })
})
