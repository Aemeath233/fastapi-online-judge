// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import type { AdminProblemDetail } from '@/api/problems'
import AdminProblemsView from '@/views/admin/AdminProblemsView.vue'

const mocks = vi.hoisted(() => ({
  list: vi.fn(),
  update: vi.fn(),
  publish: vi.fn(),
}))

vi.mock('@/api/problems', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/problems')>()),
  adminListProblems: mocks.list,
  updateProblemBatch: mocks.update,
  publishProblemBatch: mocks.publish,
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    isAdmin: true,
    user: { id: '1' },
    sessionGeneration: 1,
    write: (send: (csrf: string) => unknown) => send('csrf'),
  }),
}))

const now = '2026-12-05T00:00:00.000Z'

function row(id: string, status: AdminProblemDetail['status'] = 'published'): AdminProblemDetail {
  return {
    id,
    slug: 'problem-' + id,
    title: 'Problem ' + id,
    difficulty: 'easy',
    visibility: 'public',
    status,
    tags: [],
    versions: [],
    versions_count: 1,
    draft_version: status === 'draft'
      ? { id: '81', version_no: 1, status: 'draft', is_current: false }
      : null,
    published_version: null,
    created_at: now,
  }
}

async function mountView() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/problems', component: AdminProblemsView },
      { path: '/admin/problems/:id', component: { template: '<p>detail</p>' } },
    ],
  })
  await router.push('/admin/problems')
  const wrapper = mount(AdminProblemsView, {
    global: {
      plugins: [ElementPlus, router],
      stubs: {
        ProblemImportDialog: true,
        ElDialog: {
          props: ['modelValue', 'title'],
          template: '<section v-if="modelValue" role="dialog"><h3>{{ title }}</h3><slot /><slot name="footer" /></section>',
        },
      },
    },
  })
  await flushPromises()
  return wrapper
}

function button(wrapper: Awaited<ReturnType<typeof mountView>>, label: string) {
  const match = wrapper.findAll('button').find((item) => item.text() === label)
  if (!match) throw new Error('Missing button: ' + label)
  return match
}

beforeEach(() => {
  vi.resetAllMocks()
  mocks.list.mockImplementation(async ({ page }: { page: number }) => ({
    items: [row('11'), row('12')],
    page,
    page_size: 20,
    total: 2,
  }))
  mocks.update.mockResolvedValue({ items: [] })
  mocks.publish.mockResolvedValue({ items: [] })
})

describe('题目列表多选', () => {
  it('全是已发布题目时仍可全选并设为私有', async () => {
    const wrapper = await mountView()
    try {
      const selectAll = wrapper.get<HTMLInputElement>('label[aria-label="全选本页题目"] input')
      expect(selectAll.element.disabled).toBe(false)
      await selectAll.setValue(true)
      expect(wrapper.text()).toContain('已选 2 道题')
      expect(button(wrapper, '批量发布').element.disabled).toBe(true)
      await button(wrapper, '设为私有').trigger('click')
      expect(mocks.update).not.toHaveBeenCalled()
      await button(wrapper, '确认设为私有').trigger('click')
      await flushPromises()
      expect(mocks.update).toHaveBeenCalledExactlyOnceWith(
        { action: 'private', problem_ids: ['11', '12'] },
        'csrf', { notifyUnauthorized: expect.any(Function) },
      )
      expect(mocks.list).toHaveBeenLastCalledWith(
        expect.objectContaining({ include_archived: false }), expect.anything(),
      )
    } finally {
      wrapper.unmount()
    }
  })

  it('翻页保留选择，批量发布时只发送选中的草稿', async () => {
    mocks.list.mockImplementation(async ({ page }: { page: number }) => ({
      items: page === 1 ? [row('11')] : [row('21', 'draft')],
      page, page_size: 20, total: 21,
    }))
    const wrapper = await mountView()
    try {
      await wrapper.get('label[aria-label="选择 Problem 11"] input').setValue(true)
      await wrapper.get('button.btn-next').trigger('click')
      await flushPromises()
      await wrapper.get('label[aria-label="选择 Problem 21"] input').setValue(true)
      expect(wrapper.text()).toContain('已选 2 道题')
      await button(wrapper, '批量发布').trigger('click')
      await button(wrapper, '确认发布').trigger('click')
      await flushPromises()
      expect(mocks.publish).toHaveBeenCalledExactlyOnceWith(
        { items: [{ problem_id: '21', version_id: '81' }], visibility: 'keep' },
        'csrf', { notifyUnauthorized: expect.any(Function) },
      )
    } finally {
      wrapper.unmount()
    }
  })

  it('删除前必须确认，部分失败后只保留失败项', async () => {
    mocks.update.mockResolvedValue({ items: [
      { problem_id: '11', error: null },
      { problem_id: '12', error: { message: '题目不存在', details: null } },
    ] })
    const wrapper = await mountView()
    try {
      await wrapper.get('label[aria-label="全选本页题目"] input').setValue(true)
      await button(wrapper, '删除').trigger('click')
      expect(wrapper.get('[role="dialog"]').text()).toContain('2 道题')
      await button(wrapper, '取消').trigger('click')
      expect(mocks.update).not.toHaveBeenCalled()
      await button(wrapper, '删除').trigger('click')
      await button(wrapper, '确认删除').trigger('click')
      await flushPromises()
      expect(mocks.update).toHaveBeenCalledExactlyOnceWith(
        { action: 'archive', problem_ids: ['11', '12'] },
        'csrf', { notifyUnauthorized: expect.any(Function) },
      )
      expect(wrapper.text()).toContain('成功 1 道，失败 1 道')
      expect(wrapper.text()).toContain('已选 1 道题')
    } finally {
      wrapper.unmount()
    }
  })
})
