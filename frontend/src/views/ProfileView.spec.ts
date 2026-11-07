// @vitest-environment jsdom
/** P4-R3：管理员自视图走 /users/me；公共个人页只对普通用户开放。 */

import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'

import ProfileView from '@/views/ProfileView.vue'
import { ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const mocks = vi.hoisted(() => ({
  getMyProfile: vi.fn(),
  getPublicProfile: vi.fn(),
  getSolvedProblems: vi.fn(),
}))

vi.mock('@/api/auth', () => ({
  getMyProfile: mocks.getMyProfile,
}))

vi.mock('@/api/users', () => ({
  getPublicProfile: mocks.getPublicProfile,
  getSolvedProblems: mocks.getSolvedProblems,
}))

vi.mock('vue-router', async () => {
  const { reactive } = await vi.importActual<typeof import('vue')>('vue')
  const route = reactive({ params: {}, fullPath: '/profile' })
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

const ElCardStub = defineComponent({
  template: '<div class="card"><slot /></div>',
})

const ElTableStub = defineComponent({
  template: '<div class="table"><slot /></div>',
})

let routeRef: { params: { username?: string }; fullPath: string }
let wrapper: ReturnType<typeof mount> | null = null

interface TestUser {
  id: string
  username: string
  nickname: string
  role: 'user' | 'admin'
  status: 'active' | 'disabled'
  created_at: string
}

const adminUser: TestUser = {
  id: '2',
  username: 'root',
  nickname: '管理员',
  role: 'admin',
  status: 'active',
  created_at: '2026-11-06T00:00:00.000Z',
}

const aliceUser: TestUser = {
  id: '1',
  username: 'alice',
  nickname: 'Alice',
  role: 'user',
  status: 'active',
  created_at: '2026-11-06T00:00:00.000Z',
}

const bobUser: TestUser = {
  id: '3',
  username: 'bob',
  nickname: 'Bob',
  role: 'user',
  status: 'active',
  created_at: '2026-11-06T00:00:00.000Z',
}

const publicStats = {
  practice_solved: 1,
  practice_submissions: 2,
  practice_accepted: 1,
  last_ac_at: '2026-11-06T08:00:00.000Z',
}

const ownStats = {
  practice_solved: 2,
  practice_submissions: 5,
  practice_accepted: 3,
  last_ac_at: '2026-11-06T09:00:00.000Z',
}

function mountView(user: typeof adminUser) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useAuthStore()
  store.user = user
  wrapper = mount(ProfileView, {
    global: {
      plugins: [pinia],
      stubs: {
        'el-alert': ElAlertStub,
        'el-button': ElButtonStub,
        'el-card': ElCardStub,
        'el-table': ElTableStub,
        'el-table-column': true,
        RouterLink: true,
      },
      directives: { loading: {} },
    },
  })
  return wrapper
}

beforeEach(async () => {
  routeRef = (
    (await import('vue-router')) as unknown as { __route: typeof routeRef }
  ).__route
  routeRef.params = {}
  mocks.getMyProfile.mockResolvedValue({ user: adminUser, own_stats: ownStats })
  mocks.getPublicProfile.mockResolvedValue({ user: aliceUser, stats: publicStats })
  mocks.getSolvedProblems.mockResolvedValue({ items: [] })
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.clearAllMocks()
})

describe('ProfileView 公开资格', () => {
  it('管理员自视图不调用公开接口，展示基础资料与本人统计', async () => {
    const view = mountView(adminUser)
    await flushPromises()

    expect(mocks.getMyProfile).toHaveBeenCalledTimes(1)
    expect(mocks.getPublicProfile).not.toHaveBeenCalled()
    expect(mocks.getSolvedProblems).not.toHaveBeenCalled()
    expect(view.text()).toContain('管理员')
    expect(view.text()).toContain('@root')
    expect(view.text()).toContain('管理员账号不参与公开个人页')
    expect(view.text()).toContain('本人统计')
    expect(view.text()).toContain('2')
    expect(view.text()).toContain('5')
    expect(view.text()).toContain('3')
  })

  it('普通用户本人页面同时展示公开统计与本人统计', async () => {
    routeRef.params = { username: 'alice' }
    mocks.getSolvedProblems.mockResolvedValue({
      items: [
        {
          title: 'A+B',
          slug: 'a-plus-b',
          first_ac_at: '2026-11-06T08:00:00.000Z',
        },
      ],
    })
    mocks.getMyProfile.mockResolvedValue({ user: aliceUser, own_stats: ownStats })

    const view = mountView(aliceUser)
    await flushPromises()

    expect(mocks.getPublicProfile).toHaveBeenCalledWith('alice')
    expect(mocks.getSolvedProblems).toHaveBeenCalledWith('alice')
    expect(mocks.getMyProfile).toHaveBeenCalledTimes(1)
    expect(view.text()).toContain('公开练习统计')
    expect(view.text()).toContain('我的全部提交')
    expect(view.text()).toContain('已通过题目（1）')
  })

  it('普通用户查看他人页面只走公开接口', async () => {
    routeRef.params = { username: 'bob' }
    mocks.getPublicProfile.mockResolvedValue({ user: bobUser, stats: publicStats })

    const view = mountView(aliceUser)
    await flushPromises()

    expect(mocks.getPublicProfile).toHaveBeenCalledWith('bob')
    expect(mocks.getSolvedProblems).toHaveBeenCalledWith('bob')
    expect(mocks.getMyProfile).not.toHaveBeenCalled()
    expect(view.text()).toContain('Bob')
    expect(view.text()).toContain('公开练习统计')
    expect(view.text()).not.toContain('我的全部提交')
  })

  it('管理员查看他人页面仍走公开接口', async () => {
    routeRef.params = { username: 'alice' }

    const view = mountView(adminUser)
    await flushPromises()

    expect(mocks.getPublicProfile).toHaveBeenCalledWith('alice')
    expect(mocks.getSolvedProblems).toHaveBeenCalledWith('alice')
    expect(mocks.getMyProfile).not.toHaveBeenCalled()
    expect(view.text()).toContain('Alice')
    expect(view.text()).toContain('公开练习统计')
  })

  it('管理员访问自己用户名的公共页仍按目标资格 404', async () => {
    routeRef.params = { username: 'root' }
    mocks.getPublicProfile.mockRejectedValue(
      new ApiError({ code: 'NOT_FOUND', message: '用户不存在' }, 404),
    )

    const view = mountView(adminUser)
    await flushPromises()

    expect(mocks.getPublicProfile).toHaveBeenCalledWith('root')
    expect(mocks.getMyProfile).not.toHaveBeenCalled()
    expect(view.text()).toContain('用户不存在')
  })
})
