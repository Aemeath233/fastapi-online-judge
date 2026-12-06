// @vitest-environment jsdom

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/http'
import ProblemImportDialog from './ProblemImportDialog.vue'

const mocks = vi.hoisted(() => ({
  upload: vi.fn(),
  write: vi.fn(),
}))
vi.mock('@/api/problems', () => ({ importProblemPackage: mocks.upload }))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    isAdmin: true,
    user: { id: '1' },
    sessionGeneration: 1,
    write: mocks.write,
  }),
}))

function render() {
  return mount(ProblemImportDialog, {
    props: { modelValue: true },
    global: {
      stubs: {
        ElDialog: { template: '<div><slot /><slot name="footer" /></div>' },
        ElButton: true,
        RouterLink: { template: '<a><slot /></a>' },
      },
    },
  })
}

const result = { problem: { id: '12', title: '新题', slug: 'ssoier-3013', visibility: 'public' } }

beforeEach(() => {
  mocks.upload.mockReset()
  mocks.write.mockReset()
  mocks.write.mockImplementation((send) => send('csrf'))
})

it('选择多个文件后直接逐个上传，单个失败不影响后面的 ZIP', async () => {
  const wrapper = render()
  let reject!: (error: unknown) => void
  mocks.upload
    .mockReturnValueOnce(new Promise((_, fail) => { reject = fail }))
    .mockResolvedValueOnce(result)
  const picker = wrapper.get<HTMLInputElement>('input[type=file]')
  const click = vi.spyOn(picker.element, 'click')
  await wrapper.get('.dropzone').trigger('click')
  expect(click).toHaveBeenCalledOnce()
  expect(picker.element.multiple).toBe(true)
  const files = [new File([], 'bad.zip'), new File([], 'good.zip')]
  Object.defineProperty(picker.element, 'files', { value: files })
  await picker.trigger('change')
  expect(mocks.upload).toHaveBeenCalledTimes(1)
  reject(new ApiError({
    code: 'TEST_SUITE_INVALID',
    message: '题包格式错误',
    details: { errors: [{ message: '缺少配置', path: 'problem.json' }] },
  }, 422))
  await flushPromises()
  expect(mocks.upload.mock.calls.map(([file]) => file)).toEqual(files)
  expect(wrapper.text()).toContain('题包格式错误')
  expect(wrapper.text()).toContain('缺少配置')
  expect(wrapper.text()).toContain('编辑题目：新题')
  expect(wrapper.text()).toContain('编号 ssoier-3013')
  expect(wrapper.text()).toContain('已公开')
  expect(wrapper.emitted('imported')).toHaveLength(1)
  wrapper.unmount()
})

it('拖放直接上传 ZIP，非 ZIP 在结果中标记失败', async () => {
  const wrapper = render()
  mocks.upload.mockResolvedValueOnce({ problem: { ...result.problem, visibility: 'private' } })
  const archive = new File([], 'one.ZIP')
  await wrapper.get('.dropzone').trigger('drop', {
    dataTransfer: { files: [new File([], 'notes.txt'), archive] },
  })
  await flushPromises()
  expect(mocks.upload).toHaveBeenCalledOnce()
  expect(mocks.upload.mock.calls[0][0]).toBe(archive)
  expect(wrapper.text()).toContain('请选择 .zip 文件')
  expect(wrapper.text()).toContain('已发布 · 私有')
  wrapper.unmount()
})

it('保留包的全部具体错误，并单独标记无法确认的上传结果', async () => {
  const wrapper = render()
  const errors = Array.from({ length: 14 }, (_, index) => ({
    path: `tests/${index + 1}.out`, message: '缺少对应的输出文件',
  }))
  mocks.upload
    .mockRejectedValueOnce(new ApiError({ code: 'TEST_SUITE_INVALID', message: '测试点文件未配对', details: { errors } }, 422))
    .mockRejectedValueOnce(new ApiError({ code: 'REQUEST_TIMEOUT', message: '超时' }, 0))
    .mockRejectedValueOnce(new ApiError({ code: 'INTERNAL_ERROR', message: '请求失败' }, 413))
  await wrapper.get('.dropzone').trigger('drop', {
    dataTransfer: { files: [new File([], 'cases.zip'), new File([], 'slow.zip'), new File(['1234'], 'large.zip')] },
  })
  await flushPromises()
  const [cases, slow, large] = wrapper.findAll('.results > li')
  expect(cases.text()).toContain('查看其余 11 处问题')
  expect(cases.get('details').text()).toContain('tests/14.out')
  expect(slow.text()).toContain('待确认')
  expect(slow.text()).toContain('请先在题目列表确认是否已发布')
  expect(large.text()).toContain('4 字节，超过站点上传限制')
  expect(wrapper.get('[role=status]').text()).toContain('失败 2 个 · 待确认 1 个')
  wrapper.unmount()
})
