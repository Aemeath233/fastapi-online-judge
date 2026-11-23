// @vitest-environment jsdom
/** 本机试用 R2：内联结果只展示当前提交，终态停止轮询，旧归属不触发会话失效。 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import InlineSubmissionResult from '@/components/InlineSubmissionResult.vue'
import { ApiError } from '@/api/http'

const mocks = vi.hoisted(() => ({
  getSubmission: vi.fn(),
  getContestSubmission: vi.fn(),
  expireSession: vi.fn(),
  store: {
    user: { id: '1' } as { id: string } | null,
    expireSession: vi.fn(),
  },
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => mocks.store,
}))

vi.mock('@/api/submissions', async () => {
  const actual = await vi.importActual<typeof import('@/api/submissions')>('@/api/submissions')
  return { ...actual, getSubmission: mocks.getSubmission }
})

vi.mock('@/api/contests', async () => {
  const actual = await vi.importActual<typeof import('@/api/contests')>('@/api/contests')
  return { ...actual, getContestSubmission: mocks.getContestSubmission }
})

function detail(overrides: Record<string, unknown> = {}) {
  return {
    id: '101',
    user: { id: '1', username: 'alice', nickname: 'Alice' },
    problem: { id: '1', slug: 'a-plus-b', title: 'A+B' },
    contest_id: null,
    contest_label: null,
    language_key: 'cpp17',
    state: 'FINISHED',
    verdict: 'AC',
    effective_verdict: 'AC',
    cpu_ms: 12,
    memory_bytes: 1024 * 1024,
    is_official: true,
    submitted_at: '2026-11-23T00:00:00.000Z',
    problem_version: { id: '1', version_no: 1 },
    current_run: {
      id: 'run-1',
      generation: 1,
      state: 'FINISHED',
      verdict: 'AC',
      attempt_count: 1,
      queued_at: '2026-11-23T00:00:00.000Z',
      started_at: '2026-11-23T00:00:01.000Z',
      finished_at: '2026-11-23T00:00:02.000Z',
      max_cpu_ms: 12,
      max_memory_bytes: 1024 * 1024,
      total_cpu_ms: 12,
    },
    effective_run: null,
    rejudging: false,
    case_results: [
      { ordinal: 1, case_id: '001', verdict: 'AC', cpu_ms: 5, wall_ms: 6, memory_bytes: 1024, exit_code: 0, signal: null },
      { ordinal: 2, case_id: '002', verdict: 'WA', cpu_ms: 7, wall_ms: 8, memory_bytes: 1024, exit_code: 0, signal: null },
      { ordinal: 3, case_id: '003', verdict: 'AC', cpu_ms: 6, wall_ms: 7, memory_bytes: 1024, exit_code: 0, signal: null },
    ],
    compile_log: null,
    compile_log_truncated: false,
    internal_error_code: null,
    ...overrides,
  }
}

function mountResult() {
  return mount(InlineSubmissionResult, {
    props: {
      submissionId: '101',
      context: 'practice',
      initialState: 'QUEUED',
      initialVerdict: null,
      ownerId: '1',
    },
    global: {
      stubs: {
        'el-tag': { template: '<span class="tag"><slot /></span>' },
        'el-button': { template: '<button><slot /></button>' },
        RouterLink: { template: '<a><slot /></a>' },
      },
    },
  })
}

beforeEach(() => {
  mocks.getSubmission.mockReset()
  mocks.getContestSubmission.mockReset()
  mocks.expireSession.mockReset()
  mocks.store.user = { id: '1' }
  mocks.store.expireSession = mocks.expireSession
})

describe('InlineSubmissionResult', () => {
  it('显示当前状态、通过点与资源', async () => {
    mocks.getSubmission.mockResolvedValue(detail())
    const wrapper = mountResult()
    await flushPromises()
    expect(wrapper.text()).toContain('通过')
    expect(wrapper.text()).toContain('CPU 12 ms')
    expect(wrapper.text()).toContain('通过 2/3')
    expect(wrapper.text()).toContain('查看详情')
    wrapper.unmount()
  })

  it('重判时单独标明上次有效结果', async () => {
    mocks.getSubmission.mockResolvedValue(
      detail({
        rejudging: true,
        current_run: {
          ...detail().current_run,
          state: 'QUEUED',
          verdict: null,
          generation: 2,
          max_cpu_ms: null,
          max_memory_bytes: null,
        },
        effective_run: { ...detail().current_run, verdict: 'AC' },
      }),
    )
    const wrapper = mountResult()
    await flushPromises()
    expect(wrapper.text()).toContain('上次有效结果')
    wrapper.unmount()
  })

  it('终态后停止轮询', async () => {
    vi.useFakeTimers()
    try {
      mocks.getSubmission.mockResolvedValue(detail())
      const wrapper = mountResult()
      await flushPromises()
      expect(mocks.getSubmission).toHaveBeenCalledOnce()
      vi.advanceTimersByTime(10000)
      await flushPromises()
      expect(mocks.getSubmission).toHaveBeenCalledOnce()
      wrapper.unmount()
    } finally {
      vi.useRealTimers()
    }
  })

  it('当前账号的 401 才触发会话失效', async () => {
    mocks.getSubmission.mockRejectedValue(
      new ApiError({ code: 'AUTH_REQUIRED', message: '请先登录' }, 401),
    )
    const wrapper = mountResult()
    await flushPromises()
    expect(mocks.expireSession).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('切号后的旧结果不发请求也不触发会话失效', async () => {
    mocks.store.user = { id: '2' }
    const wrapper = mountResult()
    await flushPromises()
    expect(mocks.getSubmission).not.toHaveBeenCalled()
    expect(mocks.expireSession).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
