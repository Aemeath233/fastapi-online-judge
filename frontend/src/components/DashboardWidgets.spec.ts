// @vitest-environment jsdom
/** 工作台组件回归：首页继续练习与刷题进度语义一致性。 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import PracticeProgress from '@/components/PracticeProgress.vue'
import RecentPractice from '@/components/RecentPractice.vue'

const mocks = vi.hoisted(() => ({
  listProblems: vi.fn(),
  recentPracticeDrafts: vi.fn(),
  user: { id: '42', username: 'alice', nickname: 'Alice' },
}))

vi.mock('@/api/problems', async () => {
  const actual = await vi.importActual<typeof import('@/api/problems')>('@/api/problems')
  return { ...actual, listProblems: mocks.listProblems }
})

vi.mock('@/composables/drafts', () => ({
  recentPracticeDrafts: mocks.recentPracticeDrafts,
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: mocks.user,
    sessionGeneration: 1,
  }),
}))

const RouterLinkStub = {
  props: ['to'],
  template: '<a><slot /></a>',
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('RecentPractice', () => {
  it('首页紧凑模式下同样保留已通过草稿并把未通过排在前面', async () => {
    mocks.recentPracticeDrafts.mockReturnValue([
      { problemId: '1', language: 'cpp17', editedAt: 2000 },
      { problemId: '2', language: 'python3', editedAt: 1000 },
    ])
    mocks.listProblems.mockResolvedValue({
      items: [
        { id: '1', slug: 'a-plus-b', title: 'A+B Problem', difficulty: 'easy', tags: [], accepted_count: 1, submission_count: 2, my_practice_status: 'solved' },
        { id: '2', slug: 'reverse-num', title: '数字反转', difficulty: 'easy', tags: [], accepted_count: 1, submission_count: 3, my_practice_status: 'attempted' },
      ],
      page: 1,
      page_size: 2,
      total: 2,
    })

    const wrapper = mount(RecentPractice, {
      props: { compact: true },
      global: { stubs: { RouterLink: RouterLinkStub } },
    })
    await flushPromises()

    const links = wrapper.findAll('.recent-list a')
    expect(links).toHaveLength(2)
    expect(links[0].text()).toContain('数字反转')
    expect(links[0].text()).toContain('继续')
    expect(links[1].text()).toContain('A+B Problem')
    expect(links[1].text()).toContain('查看')
    wrapper.unmount()
  })
})

describe('PracticeProgress', () => {
  it('进度条按全部公开题目总数计算占比，避免 2/15 显示满格', async () => {
    mocks.listProblems.mockImplementation(async (params: { difficulty: string; practice_status?: string }) => {
      if (params.practice_status === 'solved') {
        return { items: [], page: 1, page_size: 1, total: params.difficulty === 'easy' ? 2 : 0 }
      }
      return {
        items: [],
        page: 1,
        page_size: 1,
        total: params.difficulty === 'easy' ? 15 : 0,
      }
    })

    const wrapper = mount(PracticeProgress, {
      global: {
        stubs: {
          RouterLink: RouterLinkStub,
          AnimatedNumber: { props: ['value'], template: '<span>{{ value ?? "—" }}</span>' },
        },
      },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('共 15 题')
    expect(wrapper.text()).toContain('道题已通过')
    expect(wrapper.text()).toContain('2/15')

    const segments = wrapper.findAll('.progress-segment')
    expect(segments).toHaveLength(1)
    expect(segments[0].attributes('style')).toContain('width: 13.3%')
    wrapper.unmount()
  })
})
