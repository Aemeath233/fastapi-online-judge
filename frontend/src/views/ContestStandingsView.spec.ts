// @vitest-environment jsdom
/** P5：比赛榜单结算状态与待判/系统错误提示的渲染。 */

import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'

import ContestStandingsView from '@/views/ContestStandingsView.vue'

const mocks = vi.hoisted(() => ({
  getContestStandings: vi.fn(),
}))

vi.mock('@/api/contests', async () => {
  const actual = await vi.importActual<typeof import('@/api/contests')>('@/api/contests')
  return { ...actual, getContestStandings: mocks.getContestStandings }
})

vi.mock('vue-router', async () => {
  const { reactive } = await vi.importActual<typeof import('vue')>('vue')
  const route = reactive({ params: { id: '7' }, fullPath: '/contests/7/standings' })
  return {
    useRoute: () => route,
    __route: route,
  }
})

const ElAlertStub = defineComponent({
  props: { title: String },
  template: '<div class="alert">{{ title }}<slot /></div>',
})

const ElButtonStub = defineComponent({
  template: '<button><slot /></button>',
})

const ElTagStub = defineComponent({
  template: '<span class="tag"><slot /></span>',
})

function standings(provisional: boolean) {
  return {
    items: [
      {
        rank: 1,
        user: { id: '1', username: 'alice', nickname: 'Alice' },
        solved: 2,
        penalty_seconds: 1500,
        last_ac_at: '2026-11-07T02:00:00.000Z',
        pending_count: 1,
        wrong_count: 2,
        ce_count: 1,
        se_count: 0,
        problems: [
          {
            label: 'A',
            status: 'solved',
            attempts: 1,
            penalty_seconds: 1200,
            first_ac_at: '2026-11-07T01:20:00.000Z',
          },
          {
            label: 'B',
            status: 'pending',
            attempts: 2,
            penalty_seconds: 0,
            first_ac_at: null,
          },
        ],
        status: 'active',
      },
    ],
    page: 1,
    page_size: 20,
    total: 1,
    generated_at: '2026-11-07T02:00:00.000Z',
    rule_version: 'acm-v1',
    provisional,
    pending_count: 3,
    unresolved_system_errors: 1,
  }
}

function mountView() {
  const wrapper = mount(ContestStandingsView, {
    global: {
      plugins: [createPinia()],
      stubs: {
        'el-alert': ElAlertStub,
        'el-button': ElButtonStub,
        'el-tag': ElTagStub,
        'el-table': true,
        'el-table-column': true,
        'el-pagination': true,
        RouterLink: true,
      },
      directives: { loading: {} },
    },
  })
  return wrapper
}

beforeEach(() => {
  vi.clearAllMocks()
})

afterEach(() => {
  vi.useRealTimers()
  vi.clearAllMocks()
})

describe('ContestStandingsView 榜单状态', () => {
  it('进行中自动刷新，结束且结算后停止轮询', async () => {
    vi.useFakeTimers()
    mocks.getContestStandings
      .mockResolvedValueOnce({ ...standings(true), phase: 'running' })
      .mockResolvedValueOnce({ ...standings(false), phase: 'ended' })
    const wrapper = mountView()
    try {
      await flushPromises()
      expect(mocks.getContestStandings).toHaveBeenCalledTimes(1)
      await vi.advanceTimersByTimeAsync(10000)
      expect(mocks.getContestStandings).toHaveBeenCalledTimes(2)
      await vi.advanceTimersByTimeAsync(60000)
      expect(mocks.getContestStandings).toHaveBeenCalledTimes(2)
      expect(wrapper.text()).toContain('当前排名')
    } finally {
      wrapper.unmount()
    }
  })

  it('存在待判提交时显示临时榜、待判与系统错误计数', async () => {
    mocks.getContestStandings.mockResolvedValue(standings(true))

    const wrapper = mountView()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('比赛榜单')
    expect(text).toContain('暂定排名')
    expect(text).toContain('3 条提交待评测')
    expect(text).toContain('1 条提交待复核')
    expect(text).not.toContain('acm-v1')
    expect(text).toContain('还有提交待处理')
    wrapper.unmount()
  })

  it('暂无待处理提交时显示当前排名，不显示暂定提示', async () => {
    mocks.getContestStandings.mockResolvedValue(standings(false))

    const wrapper = mountView()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('当前排名')
    expect(text).not.toContain('暂定排名')
    expect(text).not.toContain('还有提交待处理')
    wrapper.unmount()
  })

  it('读取失败时展示服务端错误信息', async () => {
    const { ApiError } = await import('@/api/http')
    mocks.getContestStandings.mockRejectedValue(
      new ApiError({ code: 'CONTEST_NOT_STARTED', message: '比赛尚未开始' }, 403),
    )

    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.text()).toContain('比赛尚未开始')
    wrapper.unmount()
  })
})
