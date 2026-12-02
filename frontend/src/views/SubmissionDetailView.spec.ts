// @vitest-environment jsdom
/** P4-R2：提交详情切换路由后，旧详情的迟到成功/失败与源码响应不得覆盖新提交。 */

import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'

import SubmissionDetailView from '@/views/SubmissionDetailView.vue'

const mocks = vi.hoisted(() => ({
  getSubmission: vi.fn(),
  getSubmissionSource: vi.fn(),
}))

vi.mock('@/api/submissions', () => ({
  STATE_LABELS: {
    QUEUED: '排队中',
    COMPILING: '编译中',
    RUNNING: '运行中',
    FINISHED: '已完成',
  },
  VERDICT_LABELS: { AC: '通过', WA: '答案错误' },
  getSubmission: mocks.getSubmission,
  getSubmissionSource: mocks.getSubmissionSource,
  verdictType: () => 'info',
}))

vi.mock('vue-router', async () => {
  const { reactive } = await vi.importActual<typeof import('vue')>('vue')
  const route = reactive({ params: { id: '1' }, fullPath: '/submissions/1' })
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

let routeRef: { params: { id: string }; fullPath: string }
let wrapper: ReturnType<typeof mount> | null = null

type RunState = 'QUEUED' | 'RUNNING' | 'FINISHED'

function detail(id: string, state: RunState, verdict: string | null = null) {
  return {
    id,
    problem: { slug: `p-${id}`, title: `题目 ${id}` },
    user: { username: 'alice', nickname: 'Alice' },
    submitted_at: '2026-11-06T00:00:00.000Z',
    verdict,
    state,
    current_run: {
      generation: 1,
      attempt_count: 1,
      state,
      verdict,
      cpu_ms: null,
      memory_bytes: null,
      max_cpu_ms: null,
      max_memory_bytes: null,
    },
    effective_run: null,
    case_results: [],
    compile_log: null,
    compile_log_truncated: false,
    rejudging: false,
  }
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

function mountView() {
  wrapper = mount(SubmissionDetailView, {
    global: {
      plugins: [createPinia()],
      stubs: {
        'el-alert': ElAlertStub,
        'el-button': ElButtonStub,
        'el-tag': ElTagStub,
        'el-descriptions': true,
        'el-descriptions-item': true,
        'el-table': true,
        'el-table-column': true,
        RouterLink: true,
      },
      directives: { loading: {} },
    },
  })
  return wrapper
}

beforeEach(async () => {
  vi.useFakeTimers()
  routeRef = (
    (await import('vue-router')) as unknown as { __route: typeof routeRef }
  ).__route
  routeRef.params.id = '1'
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.useRealTimers()
  vi.clearAllMocks()
})

describe('SubmissionDetailView 路由切换', () => {
  it('详情 #1 迟到 FINISHED 不覆盖已显示的 #2，轮询保持在新提交', async () => {
    const first = deferred<ReturnType<typeof detail>>()
    mocks.getSubmission.mockImplementation((id: string) =>
      id === '1' ? first.promise : Promise.resolve(detail('2', 'RUNNING')),
    )
    mocks.getSubmissionSource.mockResolvedValue({ source_code: 'source-2' })

    const view = mountView()
    await flushPromises()
    // #1 初始请求保持未完成，直接切到 #2
    expect(view.text()).toBe('')

    routeRef.params.id = '2'
    await flushPromises()
    expect(view.text()).toContain('提交 #2')
    expect(view.find('pre.source').text()).toBe('source-2')
    expect(view.text()).toContain('轮询中')

    // #1 迟到返回 FINISHED（WA）：旧代响应，必须被丢弃
    first.resolve(detail('1', 'FINISHED', 'WA'))
    await flushPromises()
    expect(view.text()).toContain('提交 #2')
    expect(view.text()).not.toContain('提交 #1')
    expect(view.find('pre.source').text()).toBe('source-2')
    expect(view.text()).toContain('轮询中')
  })

  it('源码 #1 迟到返回不覆盖 #2 已显示的源码', async () => {
    const lateSource = deferred<{ source_code: string }>()
    mocks.getSubmission.mockImplementation((id: string) =>
      Promise.resolve(detail(id, 'FINISHED', 'AC')),
    )
    mocks.getSubmissionSource.mockImplementation((id: string) =>
      id === '1' ? lateSource.promise : Promise.resolve({ source_code: 'source-2' }),
    )

    const view = mountView()
    await flushPromises()
    expect(view.text()).toContain('提交 #1')

    routeRef.params.id = '2'
    await flushPromises()
    expect(view.text()).toContain('提交 #2')
    expect(view.find('pre.source').text()).toBe('source-2')

    lateSource.resolve({ source_code: 'source-1-late' })
    await flushPromises()
    expect(view.find('pre.source').text()).toBe('source-2')
  })

  it('详情 #1 迟到错误不覆盖 #2，也不显示错误提示', async () => {
    const first = deferred<ReturnType<typeof detail>>()
    mocks.getSubmission.mockImplementation((id: string) =>
      id === '1' ? first.promise : Promise.resolve(detail('2', 'FINISHED', 'AC')),
    )
    mocks.getSubmissionSource.mockResolvedValue({ source_code: 'source-2' })

    const view = mountView()
    await flushPromises()

    routeRef.params.id = '2'
    await flushPromises()
    expect(view.text()).toContain('提交 #2')

    first.reject(new Error('late failure'))
    await flushPromises()
    expect(view.text()).toContain('提交 #2')
    expect(view.text()).not.toContain('网络错误')
    expect(view.find('pre.source').text()).toBe('source-2')
  })
})

describe('SubmissionDetailView 卸载边界', () => {
  it('初始详情挂起时卸载，迟到 RUNNING 不启动新轮询', async () => {
    const first = deferred<ReturnType<typeof detail>>()
    mocks.getSubmission.mockReturnValue(first.promise)

    const view = mountView()
    await flushPromises()
    expect(mocks.getSubmission).toHaveBeenCalledTimes(1)

    view.unmount()
    wrapper = null
    first.resolve(detail('1', 'RUNNING'))
    await flushPromises()

    expect(mocks.getSubmission).toHaveBeenCalledTimes(1)
    expect(mocks.getSubmissionSource).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(5000)
    expect(mocks.getSubmission).toHaveBeenCalledTimes(1)
  })

  it('初始详情挂起时卸载，迟到错误不重试也不启动轮询', async () => {
    const first = deferred<ReturnType<typeof detail>>()
    mocks.getSubmission.mockReturnValue(first.promise)

    const view = mountView()
    await flushPromises()

    view.unmount()
    wrapper = null
    first.reject(new Error('late failure'))
    await flushPromises()

    expect(mocks.getSubmission).toHaveBeenCalledTimes(1)
    expect(mocks.getSubmissionSource).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(5000)
    expect(mocks.getSubmission).toHaveBeenCalledTimes(1)
  })

  it('源码请求挂起时卸载，迟到源码不产生新请求', async () => {
    const source = deferred<{ source_code: string }>()
    mocks.getSubmission.mockResolvedValue(detail('1', 'FINISHED', 'AC'))
    mocks.getSubmissionSource.mockReturnValue(source.promise)

    const view = mountView()
    await flushPromises()
    expect(mocks.getSubmission).toHaveBeenCalledTimes(1)
    expect(mocks.getSubmissionSource).toHaveBeenCalledTimes(1)

    view.unmount()
    wrapper = null
    source.resolve({ source_code: 'source-late' })
    await flushPromises()

    expect(mocks.getSubmission).toHaveBeenCalledTimes(1)
    expect(mocks.getSubmissionSource).toHaveBeenCalledTimes(1)
  })
})
