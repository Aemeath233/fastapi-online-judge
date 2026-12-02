// @vitest-environment jsdom
/** P5-R A6R.4：赛中报名成功后当前页刷新题目、资格提示与请求代次。 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { reactive } from 'vue'

import ContestDetailView from '@/views/ContestDetailView.vue'
import { ApiError } from '@/api/http'

const mocks = vi.hoisted(() => ({
  getContest: vi.fn(),
  listContestProblems: vi.fn(),
  registerContest: vi.fn(),
  unregisterContest: vi.fn(),
  authenticated: true,
  routeRef: null as unknown as { params: { id: string }; fullPath: string },
}))

vi.mock('@/api/contests', async () => {
  const actual = await vi.importActual<typeof import('@/api/contests')>('@/api/contests')
  return {
    ...actual,
    getContest: mocks.getContest,
    listContestProblems: mocks.listContestProblems,
    registerContest: mocks.registerContest,
    unregisterContest: mocks.unregisterContest,
  }
})

vi.mock('vue-router', async () => {
  const { reactive } = await vi.importActual<typeof import('vue')>('vue')
  const route = reactive({ params: { id: '7' }, fullPath: '/contests/7' })
  mocks.routeRef = route
  return {
    useRoute: () => route,
    useRouter: () => ({ push: vi.fn() }),
  }
})

vi.mock('@/stores/auth', () => {
  return {
    useAuthStore: () => ({
      get isAuthenticated() {
        return mocks.authenticated
      },
      isAdmin: false,
      write: (action: (csrf: string) => unknown) => action('test-csrf'),
    }),
  }
})

function detail(id: string, registered: boolean) {
  return {
    id,
    title: `Contest ${id}`,
    description_md: '',
    phase: 'running',
    start_at: '2026-11-07T01:00:00.000Z',
    end_at: '2026-11-07T02:00:00.000Z',
    registration_open_at: '2026-11-07T00:00:00.000Z',
    registration_close_at: '2026-11-07T02:00:00.000Z',
    server_time: '2026-11-07T01:30:00.000Z',
    allowed_languages: ['cpp17'],
    penalty_seconds: 1200,
    problem_count: 1,
    registration: registered
      ? { registered: true, status: 'active' }
      : { registered: false, status: 'cancelled' },
  }
}

function notRegistered() {
  return new ApiError({ code: 'CONTEST_NOT_REGISTERED', message: '未报名该比赛' }, 403)
}

function mountView() {
  return mount(ContestDetailView, {
    global: {
      directives: { loading: {} },
      stubs: {
        'el-alert': { props: ['title'], template: '<div class="alert">{{ title }}<slot /></div>' },
        'el-button': { template: '<button><slot /></button>' },
        'el-descriptions': true,
        'el-descriptions-item': true,
        'el-table': {
          props: ['data'],
          template:
            '<div class="table"><div v-for="row in data" :key="row.label">{{ row.title }}</div><slot /></div>',
        },
        'el-table-column': true,
        'el-tag': { template: '<div class="tag"><slot /></div>' },
        RouterLink: true,
      },
    },
  })
}

function registerButton(wrapper: ReturnType<typeof mountView>) {
  return wrapper.findAll('button').find((button) => button.text() === '报名')
}

describe('ContestDetailView 赛中报名', () => {
  beforeEach(() => {
    mocks.authenticated = true
    mocks.routeRef.params.id = '7'
    mocks.routeRef.fullPath = '/contests/7'
    mocks.getContest.mockReset()
    mocks.listContestProblems.mockReset()
    mocks.registerContest.mockReset()
    mocks.unregisterContest.mockReset()
  })

  it('报名成功后立即重取题目并清除未报名提示', async () => {
    mocks.getContest.mockImplementation(async (id: string) => detail(id, false))
    mocks.listContestProblems
      .mockRejectedValueOnce(notRegistered())
      .mockResolvedValue({ items: [{ label: 'A', title: 'A+B', ordinal: 1 }] })
    mocks.registerContest.mockImplementation(async (id: string) => detail(id, true))
    const wrapper = mountView()
    try {
      await flushPromises()
      expect(wrapper.text()).toContain('未报名该比赛')
      await registerButton(wrapper)!.trigger('click')
      await flushPromises()
      expect(mocks.registerContest).toHaveBeenCalledOnce()
      expect(mocks.listContestProblems).toHaveBeenCalledTimes(2)
      expect(wrapper.text()).not.toContain('未报名该比赛')
      expect(wrapper.text()).toContain('A+B')
    } finally {
      wrapper.unmount()
    }
  })

  it('连续点击期间只发送一次报名', async () => {
    let resolveRegister: (value: ReturnType<typeof detail>) => void = () => {}
    mocks.getContest.mockImplementation(async (id: string) => detail(id, false))
    mocks.listContestProblems.mockRejectedValue(notRegistered())
    mocks.registerContest.mockImplementation(
      () => new Promise((resolve) => (resolveRegister = resolve))
    )
    const wrapper = mountView()
    try {
      await flushPromises()
      const button = registerButton(wrapper)!
      await button.trigger('click')
      await button.trigger('click')
      expect(mocks.registerContest).toHaveBeenCalledOnce()
      resolveRegister(detail('7', true))
      await flushPromises()
    } finally {
      wrapper.unmount()
    }
  })

  it('题目加载失败保留已报名状态并提供重试', async () => {
    mocks.getContest.mockImplementation(async (id: string) => detail(id, false))
    mocks.listContestProblems
      .mockRejectedValueOnce(notRegistered())
      .mockRejectedValueOnce(new ApiError({ code: 'NETWORK_ERROR', message: '题目加载失败' }, 500))
      .mockResolvedValueOnce({ items: [{ label: 'A', title: 'A+B', ordinal: 1 }] })
    mocks.registerContest.mockImplementation(async (id: string) => detail(id, true))
    const wrapper = mountView()
    try {
      await flushPromises()
      await registerButton(wrapper)!.trigger('click')
      await flushPromises()
      expect(wrapper.text()).toContain('题目加载失败')
      expect(wrapper.text()).toContain('已报名')
      const retry = wrapper.findAll('button').find((b) => b.text() === '重试加载题目')
      expect(retry).toBeDefined()
      await retry!.trigger('click')
      await flushPromises()
      expect(wrapper.text()).toContain('A+B')
      expect(wrapper.text()).not.toContain('题目加载失败')
    } finally {
      wrapper.unmount()
    }
  })

  it('切到另一场比赛后，旧报名与旧题目响应不改写当前页面', async () => {
    let resolveRegister: (value: ReturnType<typeof detail>) => void = () => {}
    mocks.getContest.mockImplementation(async (id: string) => detail(id, false))
    mocks.listContestProblems.mockRejectedValue(notRegistered())
    mocks.registerContest.mockImplementation(
      () => new Promise((resolve) => (resolveRegister = resolve))
    )
    const wrapper = mountView()
    try {
      await flushPromises()
      await registerButton(wrapper)!.trigger('click')
      mocks.routeRef.params.id = '8'
      await flushPromises()
      resolveRegister(detail('7', true))
      await flushPromises()
      expect(mocks.getContest).toHaveBeenCalledWith('8', expect.objectContaining({ signal: expect.any(AbortSignal) }))
      expect(wrapper.text()).toContain('Contest 8')
      expect(wrapper.text()).not.toContain('已报名')
    } finally {
      mocks.routeRef.params.id = '7'
      wrapper.unmount()
    }
  })

  it('卸载后迟到报名成功不再拉取题目', async () => {
    let resolveRegister: (value: ReturnType<typeof detail>) => void = () => {}
    mocks.getContest.mockImplementation(async (id: string) => detail(id, false))
    mocks.listContestProblems.mockRejectedValue(notRegistered())
    mocks.registerContest.mockImplementation(
      () => new Promise((resolve) => (resolveRegister = resolve))
    )
    const wrapper = mountView()
    await flushPromises()
    await registerButton(wrapper)!.trigger('click')
    wrapper.unmount()
    resolveRegister(detail('7', true))
    await flushPromises()
    expect(mocks.listContestProblems).toHaveBeenCalledOnce()
  })

  it('赛前只展示题目数量，不请求题目列表', async () => {
    const upcoming = { ...detail('7', false), phase: 'upcoming' }
    mocks.getContest.mockResolvedValue(upcoming)
    const wrapper = mountView()
    try {
      await flushPromises()
      expect(mocks.listContestProblems).not.toHaveBeenCalled()
      expect(wrapper.text()).toContain('题，开赛后可查看')
    } finally {
      wrapper.unmount()
    }
  })
})
