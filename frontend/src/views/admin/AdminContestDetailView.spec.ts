// @vitest-environment jsdom
/** A12R：比赛详情切赛后的详情/操作有效性与绑定版本保留。 */

import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, nextTick } from 'vue'

import AdminContestDetailView from '@/views/admin/AdminContestDetailView.vue'
import { useAuthStore } from '@/stores/auth'

const mocks = vi.hoisted(() => ({
  getContest: vi.fn(),
  updateContest: vi.fn(),
  publishContest: vi.fn(),
  cancelContest: vi.fn(),
  getCsrf: vi.fn(),
  confirm: vi.fn(),
  success: vi.fn(),
}))

vi.mock('@/api/contests', async () => {
  const actual = await vi.importActual<typeof import('@/api/contests')>('@/api/contests')
  return {
    ...actual,
    adminGetContest: mocks.getContest,
    adminUpdateContest: mocks.updateContest,
    adminPublishContest: mocks.publishContest,
    adminCancelContest: mocks.cancelContest,
  }
})

vi.mock('@/api/auth', () => ({ getCsrf: mocks.getCsrf }))

vi.mock('element-plus', () => ({
  ElMessage: { success: mocks.success, error: vi.fn(), warning: vi.fn() },
  ElMessageBox: { confirm: mocks.confirm },
}))

vi.mock('vue-router', async () => {
  const { reactive: createReactive } = await vi.importActual<typeof import('vue')>('vue')
  const route = createReactive({ params: { id: '1' }, fullPath: '/admin/contests/1' })
  return {
    useRoute: () => route,
    useRouter: () => ({ push: vi.fn() }),
    __route: route,
  }
})

const ElButtonStub = defineComponent({
  emits: ['click'],
  template: '<button @click="$emit(\'click\')"><slot /></button>',
})

const ElAlertStub = defineComponent({
  props: { title: String },
  template: '<div class="alert">{{ title }}<slot /></div>',
})

const SlotStub = defineComponent({
  template: '<div><slot /></div>',
})

const InputStub = defineComponent({
  props: { modelValue: String },
  emits: ['update:modelValue'],
  template: '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)">',
})

const BindingsStub = defineComponent({
  props: { modelValue: { type: Array, default: () => [] } },
  template: '<div class="bindings-stub">{{ JSON.stringify(modelValue) }}</div>',
})

const adminUser = {
  id: '1',
  username: 'root',
  nickname: 'Root',
  role: 'admin' as const,
  status: 'active' as const,
  created_at: '2026-11-20T00:00:00.000Z',
}

function detail(id: string, title: string, versionId = '11', versionNo = 1) {
  return {
    id,
    title,
    description_md: '',
    status: 'draft',
    phase: 'upcoming',
    start_at: '2026-12-01T02:00:00.000Z',
    end_at: '2026-12-01T04:00:00.000Z',
    registration_open_at: '2026-11-30T02:00:00.000Z',
    registration_close_at: '2026-12-01T03:00:00.000Z',
    penalty_seconds: 1200,
    allowed_languages: ['cpp17'],
    problem_count: 1,
    created_by: '1',
    created_at: '2026-11-20T00:00:00.000Z',
    published_at: null,
    problems: [
      {
        label: 'A',
        ordinal: 1,
        problem_id: `10${id}`,
        version_id: versionId,
        problem_slug: `p-${id}`,
        problem_title: `题 ${id}`,
        version_no: versionNo,
      },
    ],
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

let routeRef: { params: { id: string } }
let wrapper: ReturnType<typeof mount> | null = null

function mountView() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useAuthStore()
  store.user = adminUser
  store.csrfToken = 'csrf-1'
  store.sessionStatus = 'authenticated'
  wrapper = mount(AdminContestDetailView, {
    global: {
      plugins: [pinia],
      stubs: {
        'el-button': ElButtonStub,
        'el-alert': ElAlertStub,
        'el-tag': SlotStub,
        'el-descriptions': SlotStub,
        'el-descriptions-item': SlotStub,
        'el-card': SlotStub,
        'el-form': SlotStub,
        'el-form-item': SlotStub,
        'el-input': InputStub,
        'el-input-number': SlotStub,
        'el-checkbox-group': SlotStub,
        'el-checkbox': SlotStub,
        'el-table': SlotStub,
        'el-table-column': true,
        ContestProblemBindings: BindingsStub,
      },
      directives: { loading: {} },
    },
  })
  return { view: wrapper, store }
}

function buttonWithText(text: string) {
  const button = wrapper!.findAll('button').find((item) => item.text() === text)
  expect(button, `button ${text}`).toBeTruthy()
  return button!
}

function bindingRows(): Array<{ problemId: string; versionId: string }> {
  return wrapper!.findComponent(BindingsStub).props('modelValue') as Array<{
    problemId: string
    versionId: string
  }>
}

async function switchContest(id: string) {
  routeRef.params.id = id
  await nextTick()
  await flushPromises()
}

beforeEach(async () => {
  routeRef = ((await import('vue-router')) as unknown as { __route: typeof routeRef }).__route
  routeRef.params.id = '1'
  mocks.getContest.mockReset()
  mocks.updateContest.mockReset()
  mocks.publishContest.mockReset()
  mocks.cancelContest.mockReset()
  mocks.getCsrf.mockReset()
  mocks.confirm.mockReset()
  mocks.success.mockReset()
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.clearAllMocks()
})

describe('AdminContestDetailView（A12R）', () => {
  it('阻止发布未保存配置，保存完成前阻止发布和取消', async () => {
    mocks.getContest.mockResolvedValue(detail('1', '比赛 A'))
    const saving = deferred<ReturnType<typeof detail>>()
    mocks.updateContest.mockReturnValue(saving.promise)
    mocks.publishContest.mockResolvedValue({ ...detail('1', '新标题'), status: 'published' })
    const { view } = mountView()
    await flushPromises()
    await view.get('input').setValue('新标题')
    await buttonWithText('发布').trigger('click')
    expect(view.text()).toContain('请先保存配置')
    expect(mocks.publishContest).not.toHaveBeenCalled()

    await buttonWithText('保存配置').trigger('click')
    await flushPromises()
    expect(mocks.updateContest).toHaveBeenCalledWith('1', expect.objectContaining({ title: '新标题' }), 'csrf-1')
    await buttonWithText('发布').trigger('click')
    await buttonWithText('取消比赛').trigger('click')
    expect(mocks.publishContest).not.toHaveBeenCalled()
    expect(mocks.confirm).not.toHaveBeenCalled()
    saving.resolve(detail('1', '新标题'))
    await flushPromises()
    await buttonWithText('发布').trigger('click')
    await flushPromises()
    expect(mocks.publishContest).toHaveBeenCalledExactlyOnceWith('1', 'csrf-1')
    expect(view.text()).toContain('新标题')
  })

  it('切换比赛后旧详情迟到响应不覆盖新页，详情返回前不可提交', async () => {
    const first = deferred<ReturnType<typeof detail>>()
    const second = deferred<ReturnType<typeof detail>>()
    mocks.getContest.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)

    mountView()
    await flushPromises() // A 的 GET 挂起

    await switchContest('2')
    expect(wrapper!.text()).not.toContain('保存配置')

    second.resolve(detail('2', '比赛 B', '22', 2))
    await flushPromises()
    expect(wrapper!.find('.head h2').text()).toContain('比赛 B')
    expect(bindingRows()[0].versionId).toBe('22')

    first.resolve(detail('1', '比赛 A', '11', 1))
    await flushPromises()
    expect(wrapper!.find('.head h2').text()).toContain('比赛 B')
    expect(wrapper!.find('.head h2').text()).not.toContain('比赛 A')
    expect(bindingRows()[0]).toMatchObject({ problemId: '102', versionId: '22' })
  })

  it('保存等待 CSRF 时切赛，不再向新比赛发送旧 PATCH', async () => {
    mocks.getContest
      .mockResolvedValueOnce(detail('1', '比赛 A'))
      .mockResolvedValueOnce(detail('2', '比赛 B', '22', 2))
    const csrf = deferred<{ csrf_token: string; user_id: string; session_binding: string }>()
    mocks.getCsrf.mockReturnValueOnce(csrf.promise)

    const { store } = mountView()
    store.csrfToken = null
    await flushPromises()
    expect(wrapper!.find('.head h2').text()).toContain('比赛 A')

    await buttonWithText('保存配置').trigger('click')
    await flushPromises()

    await switchContest('2')
    expect(wrapper!.find('.head h2').text()).toContain('比赛 B')

    csrf.resolve({ csrf_token: 'fresh-csrf', user_id: '1', session_binding: 'admin-session' })
    await flushPromises()

    expect(mocks.updateContest).not.toHaveBeenCalled()
    expect(wrapper!.find('.head h2').text()).toContain('比赛 B')
    expect(bindingRows()[0].versionId).toBe('22')
  })

  it('取消确认挂起时切赛，不再取消旧比赛', async () => {
    mocks.getContest
      .mockResolvedValueOnce(detail('1', '比赛 A'))
      .mockResolvedValueOnce(detail('2', '比赛 B', '22', 2))
    const confirm = deferred<void>()
    mocks.confirm.mockReturnValueOnce(confirm.promise)

    mountView()
    await flushPromises()

    await buttonWithText('取消比赛').trigger('click')
    await flushPromises()

    await switchContest('2')
    confirm.resolve()
    await flushPromises()

    expect(mocks.cancelContest).not.toHaveBeenCalled()
    expect(wrapper!.find('.head h2').text()).toContain('比赛 B')
  })

  it('已发送保存的迟到响应不更新新比赛', async () => {
    const pending = deferred<ReturnType<typeof detail>>()
    mocks.getContest
      .mockResolvedValueOnce(detail('1', '比赛 A'))
      .mockResolvedValueOnce(detail('2', '比赛 B', '22', 2))
    mocks.updateContest.mockReturnValueOnce(pending.promise)

    mountView()
    await flushPromises()

    await buttonWithText('保存配置').trigger('click')
    await flushPromises()
    expect(mocks.updateContest.mock.calls.at(-1)?.[0]).toBe('1')

    await switchContest('2')
    expect(wrapper!.find('.head h2').text()).toContain('比赛 B')

    pending.resolve(detail('1', '比赛 A 已保存', '11', 1))
    await flushPromises()

    expect(wrapper!.find('.head h2').text()).toContain('比赛 B')
    expect(wrapper!.find('.head h2').text()).not.toContain('已保存')
    expect(bindingRows()[0].versionId).toBe('22')
    expect(mocks.success).not.toHaveBeenCalled()
  })
})
