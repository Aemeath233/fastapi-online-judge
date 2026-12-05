// @vitest-environment jsdom
/** P4-R1：草稿在语言/题目/身份切换与卸载时按旧键快照保存。 */

import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, nextTick } from 'vue'

import ProblemDetailView from '@/views/ProblemDetailView.vue'
import InlineSubmissionResult from '@/components/InlineSubmissionResult.vue'
import { draftStorageKey } from '@/composables/drafts'
import { useAuthStore } from '@/stores/auth'

const mocks = vi.hoisted(() => ({
  getProblem: vi.fn(),
  getLanguages: vi.fn(),
  createSubmission: vi.fn(),
  push: vi.fn(),
}))

vi.mock('@/api/auth', () => ({
  getCsrf: vi.fn(async () => ({ csrf_token: 'csrf-test', user_id: '1', session_binding: 'session-test', expires_at: '2026-11-06T00:00:00.000Z' })),
}))

vi.mock('@/api/submissions', () => ({
  createSubmission: mocks.createSubmission,
  getSubmission: vi.fn(() => new Promise(() => {})),
  STATE_LABELS: { QUEUED: '排队中', COMPILING: '编译中', RUNNING: '运行中', FINISHED: '已完成' },
  VERDICT_LABELS: { AC: '通过', WA: '答案错误', CE: '编译错误', SE: '系统错误' },
  verdictType: () => 'info',
}))

vi.mock('@/api/problems', () => ({
  DIFFICULTY_LABELS: { easy: '简单', medium: '中等', hard: '困难' },
  LANGUAGE_LABELS: { cpp17: 'C++17', python3: 'Python 3' },
  getProblem: mocks.getProblem,
}))

vi.mock('@/api/users', () => ({
  getLanguages: mocks.getLanguages,
}))

vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), warning: vi.fn() },
}))

vi.mock('@/components/CodeEditor.vue', async () => {
  const { defineComponent } = await vi.importActual<typeof import('vue')>('vue')
  return {
    default: defineComponent({
      props: {
        modelValue: { type: String, default: '' },
        language: { type: String, default: '' },
      },
      emits: ['update:modelValue'],
      template:
        '<textarea class="editor" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)"></textarea>',
    }),
  }
})

vi.mock('vue-router', async () => {
  const { reactive } = await vi.importActual<typeof import('vue')>('vue')
  const route = reactive({ params: { slug: 'a-plus-b' }, fullPath: '/problems/a-plus-b' })
  return {
    useRoute: () => route,
    onBeforeRouteLeave: vi.fn(),
    onBeforeRouteUpdate: vi.fn(),
    useRouter: () => ({ push: mocks.push }),
    __route: route,
  }
})

const ElSelectStub = defineComponent({
  props: { modelValue: { type: String, default: '' } },
  emits: ['update:modelValue'],
  template:
    '<select class="lang" :value="modelValue" @change="$emit(\'update:modelValue\', $event.target.value)"><slot /></select>',
})

const ElOptionStub = defineComponent({
  props: { label: String, value: String },
  template: '<option :value="value">{{ label }}</option>',
})

const ElButtonStub = defineComponent({
  emits: ['click'],
  template: '<button @click="$emit(\'click\')"><slot /></button>',
})

const problem = {
  id: '1',
  slug: 'a-plus-b',
  version: { id: '11', version_no: 1 },
  title: 'A+B 问题',
  difficulty: 'easy',
  tags: [],
  statement_md: '题目',
  input_spec_md: '',
  output_spec_md: '',
  hint_md: '',
  limits: { cpu_ms: 1000, wall_ms: 3000, memory_bytes: 268435456, output_bytes: 4194304 },
  allowed_languages: ['cpp17', 'python3'],
  samples: [],
  accepted_count: 0,
  submission_count: 0,
}

function key(userId: string | null, language: string) {
  return draftStorageKey({ userId, problemId: '1', language, context: 'practice' })
}

let routeRef: { params: { slug: string }; fullPath: string }
let wrapper: ReturnType<typeof mount> | null = null

async function mountView(userId = '1') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useAuthStore()
  store.user = {
    id: userId,
    username: `u${userId}`,
    nickname: `U${userId}`,
    role: 'user',
    status: 'active',
    created_at: '2026-11-06T00:00:00.000Z',
  }
  const current = mount(ProblemDetailView, {
    global: {
      plugins: [pinia],
      stubs: {
        'el-select': ElSelectStub,
        'el-option': ElOptionStub,
        'el-button': ElButtonStub,
        'el-tag': true,
        'el-card': true,
        'el-result': true,
        'el-alert': true,
        RouterLink: true,
        InlineSubmissionResult: true,
      },
      directives: { loading: {} },
    },
  })
  wrapper = current
  await flushPromises()
  return current
}

function editorValue(current: ReturnType<typeof mount>): string {
  return (current.find('textarea.editor').element as HTMLTextAreaElement).value
}

async function typeSource(current: ReturnType<typeof mount>, value: string): Promise<void> {
  await current.find('textarea.editor').setValue(value)
  await nextTick()
}

async function selectLanguage(current: ReturnType<typeof mount>, language: string): Promise<void> {
  await current.find('select.lang').setValue(language)
  await flushPromises()
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((res) => {
    resolve = res
  })
  return { promise, resolve }
}

beforeEach(async () => {
  Object.defineProperty(navigator, 'locks', {
    configurable: true,
    value: { request: (_key: string, write: () => void) => Promise.resolve(write()) },
  })
  localStorage.clear()
  vi.useFakeTimers()
  routeRef = (
    (await import('vue-router')) as unknown as { __route: typeof routeRef }
  ).__route
  routeRef.params.slug = 'a-plus-b'
  mocks.getProblem.mockResolvedValue(problem)
  mocks.createSubmission.mockReset()
  mocks.push.mockReset()
  mocks.getLanguages.mockResolvedValue({
    items: [
      { language_key: 'cpp17', display_name: 'C++17', enabled: true },
      { language_key: 'python3', display_name: 'Python 3', enabled: true },
    ],
  })
})

afterEach(() => {
  Reflect.deleteProperty(navigator, 'locks')
  wrapper?.unmount()
  wrapper = null
  vi.useRealTimers()
  vi.clearAllMocks()
})

describe('ProblemDetailView 草稿切换', () => {
  it('未自动保存时切换语言，最新源码按旧键保存并可恢复', async () => {
    const current = await mountView()
    await typeSource(current, 'cpp-new-source')
    await selectLanguage(current, 'python3')
    expect(localStorage.getItem(key('1', 'cpp17'))).toBe('cpp-new-source')
    expect(editorValue(current)).toContain('import sys')
    expect(localStorage.getItem(key('1', 'python3'))).not.toBe('cpp-new-source')

    await selectLanguage(current, 'cpp17')
    expect(editorValue(current)).toBe('cpp-new-source')
  })

  it('连续快速切换保留两种语言各自的编辑', async () => {
    const current = await mountView()
    await typeSource(current, 'cpp-A')
    await selectLanguage(current, 'python3')
    await typeSource(current, 'python-B')
    await selectLanguage(current, 'cpp17')
    expect(editorValue(current)).toBe('cpp-A')
    await selectLanguage(current, 'python3')
    expect(editorValue(current)).toBe('python-B')
    expect(localStorage.getItem(key('1', 'cpp17'))).toBe('cpp-A')
    expect(localStorage.getItem(key('1', 'python3'))).toBe('python-B')
  })

  it('身份切换保存旧用户草稿并按新用户键加载', async () => {
    const current = await mountView('1')
    await typeSource(current, 'user-1-code')
    const store = useAuthStore()
    store.user = {
      id: '2',
      username: 'u2',
      nickname: 'U2',
      role: 'user',
      status: 'active',
      created_at: '2026-11-06T00:00:00.000Z',
    }
    await nextTick()
    await flushPromises()
    expect(localStorage.getItem(key('1', 'cpp17'))).toBe('user-1-code')
    expect(localStorage.getItem(key('2', 'cpp17'))).toBeNull()
    expect(editorValue(current)).toContain('#include <iostream>')
  })

  it('题目切换保存旧题目草稿', async () => {
    const current = await mountView()
    await typeSource(current, 'old-problem-code')
    mocks.getProblem.mockResolvedValue({ ...problem, id: '2', slug: 'other', title: 'Other' })
    routeRef.params.slug = 'other'
    await flushPromises()
    expect(localStorage.getItem(key('1', 'cpp17'))).toBe('old-problem-code')
  })

  it('正常保存与恢复都不提示，关页前提交尚未保存的编辑', async () => {
    localStorage.setItem(key('1', 'cpp17'), 'stored-code')
    localStorage.setItem(key('1', 'python3'), 'python-keep')
    const current = await mountView()
    expect(editorValue(current)).toBe('stored-code')
    expect(current.text()).not.toMatch(/已恢复本地草稿|草稿已自动保存|清空草稿/)
    await typeSource(current, 'code-before-pagehide')
    expect(localStorage.getItem(key('1', 'cpp17'))).toBe('stored-code')
    window.dispatchEvent(new Event('pagehide'))
    expect(localStorage.getItem(key('1', 'cpp17'))).toBe('code-before-pagehide')
    expect(localStorage.getItem(key('1', 'python3'))).toBe('python-keep')
    await vi.advanceTimersByTimeAsync(1000)
    expect(current.text()).not.toContain('草稿已自动保存')

    await typeSource(current, '')
    current.unmount()
    wrapper = null
    expect(localStorage.getItem(key('1', 'cpp17'))).toBe('')
    expect(editorValue(await mountView())).toBe('')
  })

  it('旧草稿仅以恢复按钮出现，恢复后写入新键并可撤销', async () => {
    localStorage.setItem('oj:draft:v1:1:a-plus-b:cpp17:practice', 'legacy-only')
    const current = await mountView()
    const original = editorValue(current)
    expect(original).not.toBe('legacy-only')
    expect(current.text()).not.toContain('legacy-only')
    await current.findAll('button').find((button) => button.text() === '恢复旧草稿')!.trigger('click')
    expect(editorValue(current)).toBe('legacy-only')
    expect(localStorage.getItem(key('1', 'cpp17'))).toBe('legacy-only')
    await current.findAll('button').find((button) => button.text() === '撤销恢复')!.trigger('click')
    expect(editorValue(current)).toBe(original)
  })

  it('存储拒绝写入时保留编辑内容并提示保存失败', async () => {
    const current = await mountView()
    const write = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError')
    })
    try {
      await typeSource(current, 'still here')
      await vi.advanceTimersByTimeAsync(500)
      expect(current.text()).toContain('草稿保存失败')
      expect(editorValue(current)).toBe('still here')
      expect(localStorage.getItem(key('1', 'cpp17'))).toBeNull()
    } finally {
      write.mockRestore()
    }
  })

  it('旧题面迟到返回不覆盖已切换的题目上下文', async () => {
    const first = deferred<typeof problem>()
    mocks.getProblem.mockImplementation((slug: string) =>
      slug === 'a-plus-b' ? first.promise : Promise.resolve({ ...problem, id: '2', slug: 'other', title: 'Other' }),
    )
    const current = await mountView()
    expect(current.text()).toBe('')

    routeRef.params.slug = 'other'
    await flushPromises()
    expect(current.text()).toContain('Other')

    first.resolve({ ...problem, id: '1', slug: 'a-plus-b', title: 'A+B 问题' })
    await flushPromises()
    expect(current.text()).toContain('Other')
    expect(current.text()).not.toContain('A+B 问题')
  })
})

describe('ProblemDetailView 页内提交结果', () => {
  function accepted(id: string) {
    return {
      submission_id: id,
      context: 'practice',
      problem_id: '1',
      language_key: 'cpp17',
      state: 'QUEUED',
      verdict: null,
      current_run_id: `run-${id}`,
      generation: 1,
      submitted_at: '2026-11-23T00:00:00.000Z',
      location: `/submissions/${id}`,
    }
  }

  function submitButton(current: ReturnType<typeof mount>) {
    return current.findAll('button').find((button) => button.text() === '提交')
  }

  it('受理后不跳转，原地显示结果卡；再次主动提交使用新幂等键', async () => {
    mocks.createSubmission
      .mockResolvedValueOnce(accepted('101'))
      .mockResolvedValueOnce(accepted('102'))
    const current = await mountView()
    await typeSource(current, 'int main(){}')

    await submitButton(current)!.trigger('click')
    await flushPromises()
    expect(mocks.push).not.toHaveBeenCalled()
    expect(current.find('inline-submission-result-stub').exists()).toBe(true)
    const firstKey = mocks.createSubmission.mock.calls[0][1]

    await submitButton(current)!.trigger('click')
    await flushPromises()
    const secondKey = mocks.createSubmission.mock.calls[1][1]
    expect(secondKey).not.toBe(firstKey)
    expect(current.find('inline-submission-result-stub').exists()).toBe(true)
  })

  it('慢请求期间连续点击只发一次 POST', async () => {
    const pending = deferred<ReturnType<typeof accepted>>()
    mocks.createSubmission.mockReturnValue(pending.promise)
    const current = await mountView()
    await typeSource(current, 'int main(){}')

    const button = submitButton(current)!
    await button.trigger('click')
    await button.trigger('click')
    expect(mocks.createSubmission).toHaveBeenCalledOnce()
    pending.resolve(accepted('103'))
    await flushPromises()
  })

  it('切题后旧提交响应不落到新题面', async () => {
    const pending = deferred<ReturnType<typeof accepted>>()
    mocks.createSubmission.mockReturnValue(pending.promise)
    const current = await mountView()
    await typeSource(current, 'int main(){}')
    await submitButton(current)!.trigger('click')

    routeRef.params.slug = 'other'
    await flushPromises()
    pending.resolve(accepted('104'))
    await flushPromises()
    expect(current.find('inline-submission-result-stub').exists()).toBe(false)
  })

  it('同账号重登使旧提交失效，新会话仍能提交且保留草稿', async () => {
    const pending = deferred<ReturnType<typeof accepted>>()
    mocks.createSubmission
      .mockReturnValueOnce(pending.promise)
      .mockResolvedValueOnce(accepted('106'))
    const current = await mountView()
    const source = 'int main(){ return 0; }'
    await typeSource(current, source)
    await submitButton(current)!.trigger('click')
    await flushPromises()
    expect(mocks.createSubmission).toHaveBeenCalledOnce()

    useAuthStore().sessionGeneration += 1
    await flushPromises()
    expect(editorValue(current)).toBe(source)
    await submitButton(current)!.trigger('click')
    await flushPromises()
    expect(mocks.createSubmission).toHaveBeenCalledTimes(2)
    expect(current.findComponent(InlineSubmissionResult).props('submissionId')).toBe('106')

    pending.resolve(accepted('105'))
    await flushPromises()
    expect(current.findComponent(InlineSubmissionResult).props('submissionId')).toBe('106')
  })
})
