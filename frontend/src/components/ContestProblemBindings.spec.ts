// @vitest-environment jsdom
/** A12：比赛题目绑定组件的选题、版本预选、迟到响应与排序。 */

import { flushPromises, mount, type DOMWrapper, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, inject } from 'vue'

import ContestProblemBindings from '@/components/ContestProblemBindings.vue'
import { newBindingRow, type ContestBindingRow } from '@/components/contestBindings'
import { ApiError } from '@/api/http'

const mocks = vi.hoisted(() => ({
  listProblems: vi.fn(),
  listVersions: vi.fn(),
}))

vi.mock('@/api/problems', async () => {
  const actual = await vi.importActual<typeof import('@/api/problems')>('@/api/problems')
  return {
    ...actual,
    adminListProblems: mocks.listProblems,
    listVersions: mocks.listVersions,
  }
})

vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}))

const ROW_KEY = Symbol('table-row')

const TableRowProvider = defineComponent({
  props: { row: { type: Object, required: true } },
  provide() {
    return { [ROW_KEY]: this.row }
  },
  template: '<div class="table-row"><slot /></div>',
})

const ElTableStub = defineComponent({
  components: { TableRowProvider },
  props: { data: { type: Array, default: () => [] } },
  template: `
    <div class="table">
      <TableRowProvider v-for="row in data" :key="row.id" :row="row">
        <slot />
      </TableRowProvider>
    </div>
  `,
})

const ElTableColumnStub = defineComponent({
  props: { label: String, prop: String },
  setup() {
    const row = inject<Record<string, unknown> | null>(ROW_KEY, null)
    return { row }
  },
  template:
    '<span class="cell"><slot :row="row">{{ row && prop ? row[prop] : "" }}</slot></span>',
})

const ElDialogStub = defineComponent({
  props: { modelValue: Boolean, title: String },
  emits: ['update:modelValue', 'closed'],
  template: '<div v-if="modelValue" class="dialog"><slot /></div>',
})

const ElSelectStub = defineComponent({
  props: { modelValue: { default: null }, loading: Boolean, disabled: Boolean },
  emits: ['update:modelValue', 'change', 'visible-change'],
  template: '<div class="select"><slot /></div>',
})

const ElOptionStub = defineComponent({
  props: { label: String, value: { default: null } },
  template: '<span class="option">{{ label }}</span>',
})

const ElInputStub = defineComponent({
  props: { modelValue: { type: [String, Number], default: '' } },
  emits: ['update:modelValue'],
  template:
    '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
})

const ElButtonStub = defineComponent({
  emits: ['click'],
  template: '<button @click="$emit(\'click\')"><slot /></button>',
})

const ElButtonGroupStub = defineComponent({
  template: '<span class="button-group"><slot /></span>',
})

const ElAlertStub = defineComponent({
  props: { title: String },
  template: '<div class="alert">{{ title }}<slot /></div>',
})

const ElPaginationStub = defineComponent({
  props: { currentPage: Number, pageSize: Number, total: Number },
  emits: ['current-change'],
  template: '<div class="pagination"></div>',
})

function problem(id: string, title: string, slug: string, visibility = 'private') {
  return {
    id,
    slug,
    title,
    difficulty: 'easy',
    visibility,
    status: 'published',
    tags: [],
    published_version: {
      id: '10',
      version_no: 1,
      status: 'published',
      published_at: '2026-11-20T00:00:00.000Z',
      test_suite_id: '5',
      change_note: null,
      is_current: true,
    },
    draft_version: null,
    versions_count: 1,
    versions: [],
    created_at: '2026-11-20T00:00:00.000Z',
  }
}

function version(id: string, versionNo: number, isCurrent = false) {
  return {
    id,
    version_no: versionNo,
    status: 'published',
    published_at: '2026-11-20T00:00:00.000Z',
    test_suite_id: '5',
    change_note: null,
    is_current: isCurrent,
  }
}

function pageOf(items: ReturnType<typeof problem>[]) {
  return { items, page: 1, page_size: 10, total: items.length }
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

function mountBindings(rows: ContestBindingRow[]) {
  const wrapper = mount(ContestProblemBindings, {
    props: { modelValue: rows },
    global: {
      stubs: {
        'el-table': ElTableStub,
        'el-table-column': ElTableColumnStub,
        'el-dialog': ElDialogStub,
        'el-select': ElSelectStub,
        'el-option': ElOptionStub,
        'el-input': ElInputStub,
        'el-button': ElButtonStub,
        'el-button-group': ElButtonGroupStub,
        'el-alert': ElAlertStub,
        'el-pagination': ElPaginationStub,
      },
      directives: { loading: {} },
    },
  })
  return wrapper
}

function buttonWithText(root: VueWrapper | DOMWrapper<Element>, text: string) {
  const button = root.findAll('button').find((item) => item.text() === text)
  expect(button, `button ${text}`).toBeTruthy()
  return button!
}

async function openPicker(wrapper: ReturnType<typeof mount>) {
  await buttonWithText(wrapper, '选择题目').trigger('click')
  await flushPromises()
}

async function chooseInPicker(wrapper: ReturnType<typeof mount>, title: string) {
  const row = wrapper.findAll('.table-row').find((item) => item.text().includes(title))
  expect(row, `picker row ${title}`).toBeTruthy()
  await buttonWithText(row!, '选择').trigger('click')
  await flushPromises()
}

beforeEach(() => {
  mocks.listProblems.mockReset()
  mocks.listVersions.mockReset()
})

afterEach(() => {
  vi.clearAllMocks()
})

describe('ContestProblemBindings（A12）', () => {
  it('按标题选择私有已发布题并预选当前发布版本', async () => {
    mocks.listProblems.mockResolvedValue(
      pageOf([problem('101', '私有题', 'p12-private', 'private')]),
    )
    mocks.listVersions.mockResolvedValue({ items: [version('9', 1), version('10', 2, true)] })
    const rows = [newBindingRow({ label: 'A' })]
    const wrapper = mountBindings(rows)
    await flushPromises()

    await openPicker(wrapper)
    expect(mocks.listProblems).toHaveBeenCalledWith(
      expect.objectContaining({ q: undefined, status: 'published', page: 1 }),
    )
    expect(wrapper.text()).toContain('私有')

    await chooseInPicker(wrapper, '私有题')
    expect(rows[0].problemId).toBe('101')
    expect(rows[0].title).toBe('私有题')
    expect(rows[0].slug).toBe('p12-private')
    expect(rows[0].versionId).toBe('10')
    expect(mocks.listVersions).toHaveBeenCalledWith('101')
    expect(wrapper.text()).toContain('v2 · 当前发布')
    wrapper.unmount()
  })

  it('切换题目后旧版本响应被丢弃，不回填新行', async () => {
    const firstVersions = deferred<{ items: ReturnType<typeof version>[] }>()
    const secondVersions = deferred<{ items: ReturnType<typeof version>[] }>()
    mocks.listProblems
      .mockResolvedValueOnce(pageOf([problem('101', '题 A', 'a')]))
      .mockResolvedValueOnce(pageOf([problem('202', '题 B', 'b')]))
    mocks.listVersions
      .mockReturnValueOnce(firstVersions.promise)
      .mockReturnValueOnce(secondVersions.promise)

    const rows = [newBindingRow({ label: 'A' })]
    const wrapper = mountBindings(rows)
    await flushPromises()

    await openPicker(wrapper)
    await chooseInPicker(wrapper, '题 A')
    await openPicker(wrapper)
    await chooseInPicker(wrapper, '题 B')
    expect(rows[0].problemId).toBe('202')
    expect(rows[0].versionId).toBe('')

    secondVersions.resolve({ items: [version('22', 3, true)] })
    await flushPromises()
    expect(rows[0].versionId).toBe('22')

    firstVersions.resolve({ items: [version('11', 1, true)] })
    await flushPromises()
    expect(rows[0].problemId).toBe('202')
    expect(rows[0].versionId).toBe('22')
    wrapper.unmount()
  })

  it('重选同一题保留已绑定的历史版本', async () => {
    mocks.listProblems.mockResolvedValue(pageOf([problem('101', '题 A', 'a')]))
    mocks.listVersions.mockResolvedValue({ items: [version('11', 1), version('22', 2, true)] })
    const rows = [
      newBindingRow({
        label: 'A',
        problemId: '101',
        versionId: '11',
        versionNo: 1,
        title: '题 A',
        slug: 'a',
      }),
    ]
    const wrapper = mountBindings(rows)
    await flushPromises()
    expect(rows[0].versionId).toBe('11')
    expect(mocks.listVersions).toHaveBeenCalledTimes(1)

    await openPicker(wrapper)
    await chooseInPicker(wrapper, '题 A')

    expect(rows[0].problemId).toBe('101')
    expect(rows[0].versionId).toBe('11')
    expect(rows[0].versionNo).toBe(1)
    expect(mocks.listVersions).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('上移/下移只改顺序并保留每行标号与绑定', async () => {
    mocks.listVersions.mockResolvedValue({ items: [version('11', 1), version('22', 1)] })
    const rows = [
      newBindingRow({ label: 'A', problemId: '1', versionId: '11', title: '题一' }),
      newBindingRow({ label: 'B', problemId: '2', versionId: '22', title: '题二' }),
    ]
    const wrapper = mountBindings(rows)
    await flushPromises()

    const firstRow = wrapper.findAll('.binding-row')[0]
    await buttonWithText(firstRow, '下移').trigger('click')
    const emitted = wrapper.emitted('update:modelValue')?.at(-1)?.[0] as ContestBindingRow[]
    expect(emitted.map((row) => row.label)).toEqual(['B', 'A'])
    expect(emitted.map((row) => [row.problemId, row.versionId])).toEqual([
      ['2', '22'],
      ['1', '11'],
    ])
    expect(emitted[0].key).toBe(rows[1].key)
    wrapper.unmount()
  })

  it('版本加载失败显示重试，重试后保留原绑定', async () => {
    mocks.listProblems.mockResolvedValue(pageOf([problem('101', '题 A', 'a')]))
    mocks.listVersions.mockRejectedValueOnce(
      new ApiError({ code: 'NOT_FOUND', message: '版本加载失败' }, 404),
    )
    const rows = [newBindingRow({ label: 'A' })]
    const wrapper = mountBindings(rows)
    await flushPromises()

    await openPicker(wrapper)
    await chooseInPicker(wrapper, '题 A')
    expect(wrapper.text()).toContain('版本加载失败')

    mocks.listVersions.mockResolvedValueOnce({ items: [version('10', 1, true)] })
    await buttonWithText(wrapper.find('.row-alert'), '重试').trigger('click')
    await flushPromises()
    expect(rows[0].versionId).toBe('10')
    expect(wrapper.find('.row-alert').exists()).toBe(false)
    wrapper.unmount()
  })

  it('题目查询失败可重试并展示结果', async () => {
    mocks.listProblems.mockRejectedValueOnce(
      new ApiError({ code: 'INTERNAL_ERROR', message: '题库加载失败' }, 500),
    )
    const rows = [newBindingRow({ label: 'A' })]
    const wrapper = mountBindings(rows)

    await openPicker(wrapper)
    expect(wrapper.text()).toContain('题库加载失败')

    mocks.listProblems.mockResolvedValueOnce(pageOf([problem('101', '题 A', 'a', 'public')]))
    await buttonWithText(wrapper.find('.dialog'), '重试').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('题 A')
    wrapper.unmount()
  })
})
