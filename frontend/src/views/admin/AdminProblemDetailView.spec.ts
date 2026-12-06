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
  publishProblemEdit: vi.fn(),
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
    onBeforeRouteLeave: vi.fn(),
    onBeforeRouteUpdate: vi.fn(),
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

vi.mock('@/api/problems', async () => {
  const actual = await vi.importActual<typeof import('@/api/problems')>('@/api/problems')
  return {
    ...actual,
    adminGetProblem: mocks.adminGetProblem,
    adminGetVersion: mocks.adminGetVersion,
    publishProblemEdit: mocks.publishProblemEdit,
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
    status: draftOnly ? 'draft' : 'published',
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
        'router-link': true,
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
    mocks.publishProblemEdit,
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

  it('发布等待 CSRF 时切题，不发送发布请求', async () => {
    const csrf = deferred<string>()
    mocks.ensureCsrf.mockReturnValue(csrf.promise)
    const wrapper = mountView()
    await flushPromises()
    await buttonByText(wrapper, '发布')!.trigger('click')
    await vi.waitFor(() => expect(mocks.ensureCsrf).toHaveBeenCalledOnce())

    mocks.route.params.id = '2'
    await flushPromises()
    csrf.resolve('csrf-old')
    await flushPromises()
    expect(mocks.publishProblemEdit).not.toHaveBeenCalled()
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

  it('测试数据选中时不上传，发布上传期间切题则停止后续发布', async () => {
    const upload = deferred<{ test_suite_id: string; report: { case_count: number } }>()
    mocks.uploadTestSuite.mockReturnValue(upload.promise)
    const wrapper = mountView()
    await flushPromises()
    const fileInput = wrapper.find('input[type="file"][accept=".zip"]')
    Object.defineProperty(fileInput.element, 'files', {
      configurable: true,
      value: [new File(['zip'], 'data.zip', { type: 'application/zip' })],
    })
    await fileInput.trigger('change')
    expect(mocks.uploadTestSuite).not.toHaveBeenCalled()
    await buttonByText(wrapper, '发布')!.trigger('click')
    await vi.waitFor(() => expect(mocks.uploadTestSuite).toHaveBeenCalledOnce())

    mocks.route.params.id = '2'
    await flushPromises()
    upload.resolve({ test_suite_id: '99', report: { case_count: 2 } })
    await flushPromises()
    expect(mocks.publishProblemEdit).not.toHaveBeenCalled()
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

  it('已发布题目直接显示可编辑内容，放弃修改不写入服务端', async () => {
    mocks.adminGetProblem.mockResolvedValue(problem('1', false))
    mocks.adminGetVersion.mockResolvedValue({ ...versionDetail, status: 'published', statement_md: '原题面' })
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const wrapper = mountView()
    try {
      await flushPromises()
      const statement = wrapper.get('textarea')
      expect(statement.element.value).toBe('原题面')
      expect(buttonByText(wrapper, '发布')!.attributes('disabled')).toBeDefined()
      await statement.setValue('编辑中的题面')
      expect(buttonByText(wrapper, '发布')!.attributes('disabled')).toBeUndefined()
      await buttonByText(wrapper, '放弃修改')!.trigger('click')
      expect(statement.element.value).toBe('原题面')
      expect(mocks.publishProblemEdit).not.toHaveBeenCalled()
      expect(mocks.ensureCsrf).not.toHaveBeenCalled()
    } finally {
      confirm.mockRestore()
      wrapper.unmount()
    }
  })

  it('切题后迟到的版本详情不会覆盖当前编辑内容', async () => {
    const old = deferred<typeof versionDetail>()
    mocks.adminGetVersion.mockImplementation(async (id: string) =>
      id === '11' ? old.promise : { ...versionDetail, id, problem_id: '2', statement_md: '第二题' },
    )
    const wrapper = mountView()
    try {
      await flushPromises()
      mocks.route.params.id = '2'
      await flushPromises()
      old.resolve({ ...versionDetail, statement_md: '第一题旧响应' })
      await flushPromises()
      expect(wrapper.get('textarea').element.value).toBe('第二题')
    } finally {
      wrapper.unmount()
    }
  })

  it('题面内嵌样例直接提交 statement_md，不回传 samples', async () => {
    mocks.adminGetProblem.mockResolvedValue(problem('1', false))
    mocks.adminGetVersion.mockResolvedValue({
      ...versionDetail, status: 'published',
      statement_md: '正文\n\n~~~input1\n\n~~~\n\n~~~output1\n10\n~~~\n\n提示',
      samples: [{ ordinal: 1, input: '', output: '10', title: null, ref: null, explanation: null }],
    })
    mocks.publishProblemEdit.mockResolvedValue(null)
    const wrapper = mountView()
    try {
      await flushPromises()
      const editor = wrapper.get('textarea')
      expect(wrapper.findAll('textarea')).toHaveLength(1)
      expect(editor.element.value.indexOf('output1')).toBeLessThan(editor.element.value.indexOf('提示'))
      const changed = editor.element.value.replace('10', '11')
      await editor.setValue(changed)
      await buttonByText(wrapper, '发布')!.trigger('click')
      await flushPromises()
      const body = mocks.publishProblemEdit.mock.calls[0][1]
      expect(body.version.statement_md).toBe(changed)
      expect(body.version).not.toHaveProperty('samples')
    } finally {
      wrapper.unmount()
    }
  })

  it('一次发布提交最新标题和题面，连点只发送一个请求', async () => {
    const response = deferred<{ problem: ReturnType<typeof problem>; version: typeof versionDetail }>()
    mocks.publishProblemEdit.mockReturnValue(response.promise)
    const wrapper = mountView()
    try {
      await flushPromises()
      await wrapper.get('input').setValue('新标题')
      await wrapper.get('textarea').setValue('刚修改的题面')
      const publish = buttonByText(wrapper, '发布')!
      await publish.trigger('click')
      await publish.trigger('click')
      await flushPromises()
      expect(mocks.publishProblemEdit).toHaveBeenCalledExactlyOnceWith(
        '1', expect.objectContaining({
          base_version_id: '11',
          base_version_status: 'draft',
          problem: expect.objectContaining({ title: '新标题' }),
          version: expect.objectContaining({ statement_md: '刚修改的题面' }),
        }), 'csrf-1', expect.objectContaining({ notifyUnauthorized: expect.any(Function) }),
      )
      response.resolve({
        problem: { ...problem('1', false), title: '新标题' },
        version: { ...versionDetail, status: 'published', statement_md: '刚修改的题面' },
      })
      await flushPromises()
      expect(wrapper.get('h2').text()).toContain('新标题')
      expect(wrapper.get('textarea').element.value).toBe('刚修改的题面')
      expect(publish.attributes('disabled')).toBeDefined()
    } finally {
      wrapper.unmount()
    }
  })

  it('发布失败保留标题、题面和已上传数据，重试复用字符串编号', async () => {
    const suiteId = '9223372036854775807'
    mocks.uploadTestSuite.mockResolvedValue({
      test_suite_id: suiteId,
      report: { ok: true, case_count: 2, file_count: 4, total_bytes: 100, errors: [], warnings: [] },
    })
    mocks.publishProblemEdit
      .mockRejectedValueOnce(new ApiError({ code: 'VALIDATION_ERROR', message: '发布失败' }, 422))
      .mockResolvedValueOnce({
        problem: { ...problem('1', false), title: '保留标题' },
        version: { ...versionDetail, status: 'published', statement_md: '保留题面', test_suite_id: suiteId },
      })
    const wrapper = mountView()
    try {
      await flushPromises()
      await wrapper.get('input').setValue('保留标题')
      await wrapper.get('textarea').setValue('保留题面')
      const fileInput = wrapper.get('input[type="file"][accept=".zip"]')
      Object.defineProperty(fileInput.element, 'files', {
        configurable: true,
        value: [new File(['zip'], 'data.zip')],
      })
      await fileInput.trigger('change')
      await buttonByText(wrapper, '发布')!.trigger('click')
      await flushPromises()
      expect(wrapper.get('input').element.value).toBe('保留标题')
      expect(wrapper.get('textarea').element.value).toBe('保留题面')
      expect(mocks.error).toHaveBeenCalledWith('发布失败')
      await buttonByText(wrapper, '发布')!.trigger('click')
      await flushPromises()
      expect(mocks.uploadTestSuite).toHaveBeenCalledOnce()
      expect(mocks.publishProblemEdit.mock.calls.map(([, body]) => body.version.test_suite_id)).toEqual([suiteId, suiteId])
    } finally {
      wrapper.unmount()
    }
  })

  it('附件留在当前表单中，发布失败后重试仍发送同一份内容', async () => {
    mocks.publishProblemEdit.mockRejectedValue(new ApiError({ code: 'VALIDATION_ERROR', message: '请检查题面' }, 422))
    const wrapper = mountView()
    try {
      await flushPromises()
      const input = wrapper.get('input[type="file"][multiple]')
      Object.defineProperty(input.element, 'files', {
        configurable: true, value: [new File(['notes'], 'note.txt', { type: 'text/plain' })],
      })
      await input.trigger('change')
      await vi.waitFor(() => expect(wrapper.text()).toContain('note.txt'))
      expect(mocks.publishProblemEdit).not.toHaveBeenCalled()
      await buttonByText(wrapper, '发布')!.trigger('click')
      await flushPromises()
      await buttonByText(wrapper, '发布')!.trigger('click')
      await flushPromises()
      const changes = { remove: [], add: [{ filename: 'note.txt', content_base64: 'bm90ZXM=' }] }
      expect(mocks.publishProblemEdit.mock.calls.map(([, body]) => body.attachments)).toEqual([changes, changes])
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
