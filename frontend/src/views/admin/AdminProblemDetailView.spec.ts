// @vitest-environment jsdom
/** A13R R2：后台题目动作在确认后、CSRF 后与发送前都必须仍属于原页面/账号/目标。 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'

import { ApiError, setUnauthorizedHandler } from '@/api/http'
import AdminProblemDetailView from '@/views/admin/AdminProblemDetailView.vue'

const mocks = vi.hoisted(() => ({
  adminGetProblem: vi.fn(),
  adminGetVersion: vi.fn(),
  updateProblem: vi.fn(),
  updateVersion: vi.fn(),
  publishVersion: vi.fn(),
  createVersion: vi.fn(),
  archiveProblem: vi.fn(),
  uploadTestSuite: vi.fn(),
  ensureCsrf: vi.fn(),
  confirm: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
  push: vi.fn(),
  route: null as unknown as { params: { id: string } },
  store: {
    user: { id: '1', role: 'admin' } as { id: string; role: string } | null,
    isAuthenticated: true,
    isAdmin: true,
    sessionGeneration: 1,
    ensureCsrf: vi.fn(),
    write: async (action: (csrf: string) => unknown) => action(await mocks.ensureCsrf()),
  },
}))

vi.mock('vue-router', async () => {
  const { reactive: r } = await vi.importActual<typeof import('vue')>('vue')
  mocks.route = r({ params: { id: '1' } }) as unknown as { params: { id: string } }
  return {
    useRoute: () => mocks.route,
    useRouter: () => ({ push: mocks.push }),
  }
})

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => mocks.store,
}))

vi.mock('element-plus', () => ({
  ElMessage: { success: mocks.success, error: mocks.error, warning: vi.fn() },
  ElMessageBox: { confirm: mocks.confirm },
}))

vi.mock('@/api/markdown', () => ({ renderMarkdown: (value: string) => value }))

vi.mock('@/api/problems', async () => {
  const actual = await vi.importActual<typeof import('@/api/problems')>('@/api/problems')
  return {
    ...actual,
    adminGetProblem: mocks.adminGetProblem,
    adminGetVersion: mocks.adminGetVersion,
    updateProblem: mocks.updateProblem,
    updateVersion: mocks.updateVersion,
    publishVersion: mocks.publishVersion,
    createVersion: mocks.createVersion,
    archiveProblem: mocks.archiveProblem,
    uploadTestSuite: mocks.uploadTestSuite,
  }
})

const versionSummary = { id: '11', version_no: 1, status: 'draft', is_current: false, published_at: null, change_note: null }
const publishedSummary = { ...versionSummary, status: 'published', is_current: true, published_at: '2026-11-25T08:00:00.000Z' }
const versionDetail = {
  id: '11',
  problem_id: '1',
  version_no: 1,
  status: 'draft',
  statement_md: '',
  input_spec_md: '',
  output_spec_md: '',
  hint_md: null,
  samples: [],
  limits: { cpu_ms: 1000, wall_ms: 3000, memory_bytes: 268435456, output_bytes: 4194304 },
  checker: 'tokens',
  allowed_languages: ['cpp17'],
  test_suite_id: null,
  change_note: null,
  published_at: null,
}

function problem(id = '1', draftOnly = true) {
  const draft = { ...versionSummary, id: id === '2' ? '21' : '11' }
  return {
    id,
    title: `Problem ${id}`,
    slug: `problem-${id}`,
    difficulty: 'easy',
    visibility: 'private',
    status: 'published',
    tags: [],
    versions_count: 1,
    versions: [draftOnly ? draft : publishedSummary],
    draft_version: draftOnly ? draft : null,
    published_version: draftOnly ? null : publishedSummary,
  }
}

const ElButtonStub = defineComponent({
  props: { disabled: Boolean, loading: Boolean },
  emits: ['click'],
  template: '<button :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
})

function mountView() {
  return mount(AdminProblemDetailView, {
    global: {
      directives: { loading: {} },
      stubs: {
        'el-button': ElButtonStub,
        'el-alert': { template: '<div class="alert"><slot /></div>' },
        'el-card': { template: '<section><slot name="header" /><slot /></section>' },
        'el-form': { template: '<form><slot /></form>' },
        'el-form-item': { template: '<div><slot /></div>' },
        'el-input': {
          props: ['type', 'modelValue'],
          emits: ['update:modelValue'],
          template: `<textarea v-if="type === 'textarea'" :value="modelValue" @input="$emit('update:modelValue', $event.target.value)" />
            <input v-else :value="modelValue" @input="$emit('update:modelValue', $event.target.value)" />`,
        },
        'el-input-number': true,
        'el-select': true,
        'el-option': true,
        'el-radio': true,
        'el-radio-group': true,
        'el-checkbox': true,
        'el-checkbox-group': true,
        'el-tabs': { template: '<div><slot /></div>' },
        'el-tab-pane': { template: '<div><slot /></div>' },
        'el-tag': true,
      },
    },
  })
}

function buttonByText(wrapper: ReturnType<typeof mountView>, text: string) {
  return wrapper.findAll('button').find((button) => button.text().includes(text))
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

beforeEach(() => {
  for (const fn of [
    mocks.adminGetProblem,
    mocks.adminGetVersion,
    mocks.updateProblem,
    mocks.updateVersion,
    mocks.publishVersion,
    mocks.createVersion,
    mocks.archiveProblem,
    mocks.uploadTestSuite,
    mocks.ensureCsrf,
    mocks.confirm,
    mocks.success,
    mocks.error,
  ]) {
    fn.mockReset()
  }
  mocks.store.ensureCsrf = mocks.ensureCsrf
  mocks.route.params.id = '1'
  mocks.store.user = { id: '1', role: 'admin' }
  mocks.store.isAuthenticated = true
  mocks.store.isAdmin = true
  mocks.store.sessionGeneration = 1
  mocks.adminGetProblem.mockImplementation(async (id: string) => problem(id))
  mocks.adminGetVersion.mockImplementation(async (id: string) => ({
    ...versionDetail, id, problem_id: id === '21' ? '2' : '1',
  }))
  mocks.ensureCsrf.mockResolvedValue('csrf-1')
})

describe('AdminProblemDetailView 页面归属', () => {
  it('归档确认挂起时卸载页面，确认后不发送', async () => {
    const confirm = deferred<void>()
    mocks.confirm.mockReturnValue(confirm.promise)
    const wrapper = mountView()
    await flushPromises()
    await buttonByText(wrapper, '归档')!.trigger('click')
    expect(mocks.confirm).toHaveBeenCalledOnce()
    wrapper.unmount()
    confirm.resolve()
    await flushPromises()
    expect(mocks.archiveProblem).not.toHaveBeenCalled()
  })

  it('确认通过但 CSRF 挂起时切题，不再发送归档', async () => {
    const csrf = deferred<string>()
    mocks.confirm.mockResolvedValue(undefined)
    mocks.ensureCsrf.mockReturnValue(csrf.promise)
    const wrapper = mountView()
    await flushPromises()
    await buttonByText(wrapper, '归档')!.trigger('click')
    await vi.waitFor(() => expect(mocks.ensureCsrf).toHaveBeenCalledOnce())

    mocks.route.params.id = '2'
    await flushPromises()
    await vi.waitFor(() => expect(wrapper.text()).toContain('Problem 2'))
    csrf.resolve('csrf-old')
    await flushPromises()
    expect(mocks.archiveProblem).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('保存资料等待 CSRF 时切题，不发送 PATCH', async () => {
    const csrf = deferred<string>()
    mocks.ensureCsrf.mockReturnValue(csrf.promise)
    const wrapper = mountView()
    await flushPromises()
    await buttonByText(wrapper, '保存题目信息')!.trigger('click')
    await vi.waitFor(() => expect(mocks.ensureCsrf).toHaveBeenCalledOnce())

    mocks.route.params.id = '2'
    await flushPromises()
    csrf.resolve('csrf-old')
    await flushPromises()
    expect(mocks.updateProblem).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('当前页面有效归档只调用一次，取消后可重试', async () => {
    mocks.confirm.mockRejectedValueOnce(new Error('cancel')).mockResolvedValueOnce(undefined)
    mocks.archiveProblem.mockResolvedValue(undefined)
    const wrapper = mountView()
    await flushPromises()
    expect(wrapper.text()).toContain('Problem 1')

    await buttonByText(wrapper, '归档')!.trigger('click')
    await flushPromises()
    expect(mocks.archiveProblem).not.toHaveBeenCalled()

    await buttonByText(wrapper, '归档')!.trigger('click')
    await flushPromises()
    expect(mocks.confirm).toHaveBeenCalledTimes(2)
    expect(mocks.ensureCsrf).toHaveBeenCalled()
    expect(mocks.archiveProblem).toHaveBeenCalledOnce()
    expect(mocks.archiveProblem).toHaveBeenCalledWith(
      '1', 'csrf-1', { notifyUnauthorized: expect.any(Function) },
    )
    wrapper.unmount()
  })

  it('上传返回时已切题，不再发送草稿绑定', async () => {
    const upload = deferred<{ test_suite_id: string; report: { case_count: number } }>()
    mocks.uploadTestSuite.mockReturnValue(upload.promise)
    const wrapper = mountView()
    await flushPromises()
    const fileInput = wrapper.find('input[type="file"]')
    Object.defineProperty(fileInput.element, 'files', {
      configurable: true,
      value: [new File(['zip'], 'data.zip', { type: 'application/zip' })],
    })
    await fileInput.trigger('change')
    await vi.waitFor(() => expect(mocks.uploadTestSuite).toHaveBeenCalledOnce())

    mocks.route.params.id = '2'
    await flushPromises()
    upload.resolve({ test_suite_id: '99', report: { case_count: 2 } })
    await flushPromises()
    expect(mocks.updateVersion).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('归档确认挂起时退出管理员会话，确认后不发送', async () => {
    const confirm = deferred<void>()
    mocks.confirm.mockReturnValue(confirm.promise)
    const wrapper = mountView()
    await flushPromises()
    await buttonByText(wrapper, '归档')!.trigger('click')
    mocks.store.user = null
    mocks.store.isAuthenticated = false
    mocks.store.sessionGeneration = 2
    confirm.resolve()
    await flushPromises()
    expect(mocks.archiveProblem).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('新建草稿后收到旧题刷新，保存仍只发往当前题草稿', async () => {
    const refresh = deferred<ReturnType<typeof problem>>()
    const aDraft = { ...versionSummary, id: '12', version_no: 2 }
    mocks.adminGetProblem.mockResolvedValueOnce(problem('1', false)).mockImplementation(
      async (id: string) => id === '1' ? refresh.promise : problem(id),
    )
    mocks.adminGetVersion.mockImplementation(async (id: string) => ({
      ...versionDetail,
      status: id === '11' ? 'published' : 'draft',
      id,
      problem_id: id === '21' ? '2' : '1',
      version_no: id === '12' ? 2 : 1,
    }))
    mocks.createVersion.mockResolvedValue(aDraft)
    mocks.updateVersion.mockImplementation(async (id: string) => ({
      ...versionDetail, id, problem_id: id === '21' ? '2' : '1',
    }))
    const wrapper = mountView()
    try {
      await flushPromises()
      await buttonByText(wrapper, '编辑题目')!.trigger('click')
      await flushPromises()
      expect(mocks.createVersion).toHaveBeenCalledOnce()

      mocks.route.params.id = '2'
      await flushPromises()
      expect(wrapper.text()).toContain('Problem 2')
      refresh.resolve({ ...problem(), draft_version: aDraft, versions: [aDraft] })
      await flushPromises()

      await buttonByText(wrapper, '保存草稿')!.trigger('click')
      await flushPromises()
      expect(mocks.updateVersion).toHaveBeenCalledOnce()
      expect(mocks.updateVersion.mock.calls[0][0]).toBe('21')
      expect(mocks.adminGetVersion.mock.calls.map(([id]) => id)).not.toContain('12')
    } finally {
      wrapper.unmount()
    }
  })

  it('查看已发布题目不创建草稿，点编辑后打开草稿', async () => {
    const draft = { ...versionSummary, id: '12', version_no: 2 }
    mocks.createVersion.mockResolvedValue(draft)
    mocks.adminGetProblem
      .mockResolvedValueOnce(problem('1', false))
      .mockResolvedValueOnce({ ...problem('1', false), versions: [publishedSummary, draft], draft_version: draft })
    mocks.adminGetVersion.mockImplementation(async (id: string) => ({
      ...versionDetail, id, status: id === '12' ? 'draft' : 'published', version_no: id === '12' ? 2 : 1,
    }))
    const wrapper = mountView()
    try {
      await flushPromises()
      expect(mocks.createVersion).not.toHaveBeenCalled()
      expect(buttonByText(wrapper, '保存草稿')).toBeUndefined()
      await buttonByText(wrapper, '编辑题目')!.trigger('click')
      await flushPromises()
      expect(mocks.createVersion).toHaveBeenCalledOnce()
      expect(wrapper.text()).toContain('题目内容（草稿）')
      expect(buttonByText(wrapper, '发布更新')).toBeDefined()
      expect(mocks.adminGetVersion.mock.calls.map(([id]) => id)).toEqual(['11', '12'])
    } finally {
      wrapper.unmount()
    }
  })

  it('直接发布先保存当前题面，保存未完成时只能发送一次', async () => {
    const saving = deferred<typeof versionDetail>()
    mocks.updateVersion.mockReturnValue(saving.promise)
    mocks.publishVersion.mockResolvedValue({ ...versionDetail, status: 'published' })
    const wrapper = mountView()
    try {
      await flushPromises()
      await wrapper.get('textarea').setValue('刚修改的题面')
      const publish = buttonByText(wrapper, '发布题目')!
      await publish.trigger('click')
      await publish.trigger('click')
      await flushPromises()
      expect(mocks.publishVersion).not.toHaveBeenCalled()
      expect(mocks.updateVersion).toHaveBeenCalledExactlyOnceWith(
        '11', expect.objectContaining({ statement_md: '刚修改的题面' }), 'csrf-1',
        expect.objectContaining({ notifyUnauthorized: expect.any(Function) }),
      )
      mocks.adminGetProblem.mockResolvedValue(problem('1', false))
      mocks.adminGetVersion.mockResolvedValue({ ...versionDetail, status: 'published' })
      saving.resolve({ ...versionDetail, statement_md: '刚修改的题面' })
      await flushPromises()
      expect(mocks.publishVersion).toHaveBeenCalledOnce()
      expect(buttonByText(wrapper, '编辑题目')).toBeDefined()
    } finally {
      wrapper.unmount()
    }
  })

  it('另一个标签页已创建草稿时直接打开那份草稿', async () => {
    const draft = { ...versionSummary, id: '12', version_no: 2 }
    mocks.adminGetProblem
      .mockResolvedValueOnce(problem('1', false))
      .mockResolvedValueOnce({ ...problem('1', false), draft_version: draft })
    mocks.adminGetVersion.mockImplementation(async (id: string) => ({
      ...versionDetail, id, status: id === '12' ? 'draft' : 'published',
    }))
    mocks.createVersion.mockRejectedValue(new ApiError(
      { code: 'DRAFT_ALREADY_EXISTS', message: '已有草稿' }, 409,
    ))
    const wrapper = mountView()
    try {
      await flushPromises()
      await buttonByText(wrapper, '编辑题目')!.trigger('click')
      await flushPromises()
      expect(buttonByText(wrapper, '保存草稿')).toBeDefined()
      expect(mocks.adminGetVersion.mock.calls.map(([id]) => id)).toEqual(['11', '12'])
      expect(mocks.error).not.toHaveBeenCalled()
    } finally {
      wrapper.unmount()
    }
  })

  it.each([true, false])('后台题目 401 依页面归属通知全局（仍有效=%s）', async (current) => {
    const { adminGetProblem } = await vi.importActual<typeof import('@/api/problems')>(
      '@/api/problems',
    )
    const response = deferred<Response>()
    const fetchMock = vi.fn().mockReturnValue(response.promise)
    const unauthorized = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    setUnauthorizedHandler(unauthorized)
    mocks.adminGetProblem.mockImplementation(adminGetProblem)
    const wrapper = mountView()
    try {
      await flushPromises()
      expect(fetchMock).toHaveBeenCalledOnce()
      if (!current) {
        wrapper.unmount()
        mocks.store.user = { id: '2', role: 'admin' }
        mocks.store.sessionGeneration += 1
      }
      response.resolve(Response.json(
        { code: 'SESSION_EXPIRED', message: '会话已失效' },
        { status: 401 },
      ))
      await flushPromises()
      expect(unauthorized).toHaveBeenCalledTimes(current ? 1 : 0)
    } finally {
      if (current) wrapper.unmount()
      setUnauthorizedHandler(null)
      vi.unstubAllGlobals()
    }
  })
})
