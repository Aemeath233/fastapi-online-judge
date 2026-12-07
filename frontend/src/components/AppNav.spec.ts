// @vitest-environment jsdom
/** 本机试用 R5：顶栏公共入口、账号菜单、管理员分组与退出防重入。 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AppNav from '@/components/AppNav.vue'
import { ApiError } from '@/api/http'

const mocks = vi.hoisted(() => ({
  logout: vi.fn(),
  replace: vi.fn(),
  error: vi.fn(),
  state: {
    authenticated: false,
    admin: false,
    user: null as null | { username: string; nickname: string },
  },
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    get isAuthenticated() {
      return mocks.state.authenticated
    },
    get isAdmin() {
      return mocks.state.admin
    },
    get user() {
      return mocks.state.user
    },
    logout: mocks.logout,
  }),
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ path: '/' }),
  useRouter: () => ({ replace: mocks.replace }),
}))

vi.mock('element-plus', () => ({
  ElMessage: { error: mocks.error },
}))

function mountNav() {
  return mount(AppNav, {
    global: {
      stubs: {
        RouterLink: {
          props: ['to'],
          template: '<a :href="typeof to === \'string\' ? to : undefined"><slot /></a>',
        },
      },
    },
  })
}

function deferred() {
  let resolve!: (value: boolean) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<boolean>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

beforeEach(() => {
  mocks.logout.mockReset()
  mocks.replace.mockReset()
  mocks.error.mockReset()
  mocks.state.authenticated = false
  mocks.state.admin = false
  mocks.state.user = null
})

describe('AppNav', () => {
  it('匿名显示四个公共入口与登录注册', () => {
    const wrapper = mountNav()
    expect(wrapper.text()).toContain('题库')
    expect(wrapper.text()).toContain('比赛')
    expect(wrapper.text()).toContain('提交记录')
    expect(wrapper.text()).toContain('排行榜')
    expect(wrapper.text()).toContain('登录')
    expect(wrapper.text()).toContain('注册')
    expect(wrapper.text()).not.toContain('个人中心')
    wrapper.unmount()
  })

  it('登录用户通过账号菜单进入个人中心、设置与退出', () => {
    mocks.state.authenticated = true
    mocks.state.user = { username: 'alice', nickname: 'Alice' }
    const wrapper = mountNav()
    expect(wrapper.text()).toContain('Alice')
    expect(wrapper.text()).toContain('个人中心')
    expect(wrapper.text()).toContain('账号设置')
    expect(wrapper.text()).toContain('退出登录')
    expect(wrapper.text()).not.toContain('题目管理')
    wrapper.unmount()
  })

  it('管理员额外显示直达后台的管理入口', () => {
    mocks.state.authenticated = true
    mocks.state.admin = true
    mocks.state.user = { username: 'admin', nickname: 'Root' }
    const wrapper = mountNav()
    const adminLink = wrapper.get('a.admin-entry')
    expect(adminLink.text()).toContain('管理')
    expect(adminLink.attributes('href')).toBe('/admin')
    expect(wrapper.text()).not.toContain('题目管理')
    expect(wrapper.text()).not.toContain('比赛管理')
    expect(wrapper.text()).not.toContain('用户管理')
    expect(wrapper.text()).not.toContain('运维')
    wrapper.unmount()
  })

  it('慢退出期间连续点击只发一次，成功后回首页', async () => {
    mocks.state.authenticated = true
    mocks.state.user = { username: 'alice', nickname: 'Alice' }
    const pending = deferred()
    mocks.logout.mockReturnValue(pending.promise)
    const wrapper = mountNav()
    const button = wrapper.find('button.logout')
    await button.trigger('click')
    await button.trigger('click')
    expect(mocks.logout).toHaveBeenCalledOnce()
    pending.resolve(true)
    await flushPromises()
    expect(mocks.replace).toHaveBeenCalledWith({ name: 'home' })
    wrapper.unmount()
  })

  it('退出失败显示真实错误并允许重试', async () => {
    mocks.state.authenticated = true
    mocks.state.user = { username: 'alice', nickname: 'Alice' }
    mocks.logout.mockRejectedValueOnce(new ApiError({ code: 'NETWORK', message: '网络错误' }, 500))
    const wrapper = mountNav()
    await wrapper.find('button.logout').trigger('click')
    await flushPromises()
    expect(mocks.error).toHaveBeenCalledWith('网络错误')
    expect(mocks.replace).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
