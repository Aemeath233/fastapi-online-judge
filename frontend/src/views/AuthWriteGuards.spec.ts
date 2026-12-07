// @vitest-environment jsdom
/** 本机试用 R1：注册/登录/设置的表单写操作在慢请求下只发一次。 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'

import LoginView from '@/views/LoginView.vue'
import RegisterView from '@/views/RegisterView.vue'
import SettingsView from '@/views/SettingsView.vue'

const mocks = vi.hoisted(() => ({
  register: vi.fn(),
  login: vi.fn(),
  updateProfile: vi.fn(),
  updateNickname: vi.fn(),
  changePassword: vi.fn(),
  write: vi.fn(),
  push: vi.fn(),
  replace: vi.fn(),
  success: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
  user: {
    id: '1',
    username: 'alice',
    nickname: 'Alice',
    role: 'user' as const,
    status: 'active' as const,
    created_at: '2026-11-06T00:00:00.000Z',
    bio: null,
    organization: null,
    website: null,
    default_language: null,
    avatar_color: null,
  },
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: mocks.user,
    sessionGeneration: 1,
    isAuthenticated: true,
    isAdmin: false,
    register: mocks.register,
    login: mocks.login,
    updateProfile: mocks.updateProfile,
    updateNickname: mocks.updateNickname,
    changePassword: mocks.changePassword,
    write: mocks.write,
  }),
}))

vi.mock('@/api/auth', () => ({
  getEmailStatus: async () => ({ verification_required: false, available: false }),
  getVerifiedEmail: async () => ({ email: null, verified_at: null }),
  getActiveSessions: async () => ({ items: [], total: 0 }),
  revokeOtherSessions: vi.fn(),
  revokeSession: vi.fn(),
}))

vi.mock('@/api/users', () => ({
  getLanguages: async () => ({ items: [] }),
}))

vi.mock('vue-router', async () => {
  const { reactive } = await vi.importActual<typeof import('vue')>('vue')
  return {
    useRoute: () => reactive({ query: {}, fullPath: '/' }),
    useRouter: () => ({ push: mocks.push, replace: mocks.replace }),
  }
})

vi.mock('element-plus', () => ({
  ElMessage: {
    success: mocks.success,
    warning: mocks.warning,
    error: mocks.error,
  },
}))

const ElFormStub = defineComponent({
  emits: ['submit'],
  template: '<form @submit.prevent="$emit(\'submit\', $event)"><slot /></form>',
})

const ElFormItemStub = defineComponent({
  template: '<div class="form-item"><slot /></div>',
})

const ElInputStub = defineComponent({
  props: { modelValue: { type: String, default: '' } },
  emits: ['update:modelValue'],
  template:
    '<input :value="modelValue" :placeholder="$attrs.placeholder" @input="$emit(\'update:modelValue\', $event.target.value)" />',
})

const ElButtonStub = defineComponent({
  props: {
    nativeType: { type: String, default: 'button' },
    disabled: { type: Boolean, default: false },
  },
  emits: ['click'],
  template: '<button :type="nativeType" :disabled="disabled"><slot /></button>',
})

function globalStubs() {
  return {
    stubs: {
      'el-form': ElFormStub,
      'el-form-item': ElFormItemStub,
      'el-input': ElInputStub,
      'el-button': ElButtonStub,
      'el-card': { template: '<section><slot name="header" /><slot /></section>' },
      'el-select': { template: '<select><slot /></select>' },
      'el-option': true,
      'el-switch': true,
      'el-alert': true,
      RouterLink: true,
    },
  }
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((res) => {
    resolve = res
  })
  return { promise, resolve }
}

beforeEach(() => {
  mocks.register.mockReset()
  mocks.login.mockReset()
  mocks.updateProfile.mockReset()
  mocks.updateNickname.mockReset()
  mocks.changePassword.mockReset()
  mocks.write.mockReset()
  mocks.push.mockReset()
  mocks.replace.mockReset()
  mocks.success.mockReset()
  mocks.warning.mockReset()
  mocks.error.mockReset()
})

describe('注册与登录防重入', () => {
  it('慢注册请求期间连续提交只发一次', async () => {
    const pending = deferred<void>()
    mocks.register.mockReturnValue(pending.promise)
    const wrapper = mount(RegisterView, { global: globalStubs() })
    const inputs = wrapper.findAll('input')
    await inputs[0].setValue('alice')
    await inputs[2].setValue('AliceP7!2026')
    await inputs[3].setValue('AliceP7!2026')

    await wrapper.find('form').trigger('submit')
    await wrapper.find('form').trigger('submit')
    expect(mocks.register).toHaveBeenCalledOnce()

    pending.resolve()
    await flushPromises()
    expect(mocks.success).toHaveBeenCalledOnce()
    expect(mocks.push).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('失败后释放在途状态，可以重试', async () => {
    mocks.register.mockRejectedValueOnce(new Error('network')).mockResolvedValueOnce(undefined)
    const wrapper = mount(RegisterView, { global: globalStubs() })
    const inputs = wrapper.findAll('input')
    await inputs[0].setValue('alice')
    await inputs[2].setValue('AliceP7!2026')
    await inputs[3].setValue('AliceP7!2026')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(mocks.register).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('慢登录请求期间连续提交只发一次', async () => {
    const pending = deferred<void>()
    mocks.login.mockReturnValue(pending.promise)
    const wrapper = mount(LoginView, { global: globalStubs() })
    const inputs = wrapper.findAll('input')
    await inputs[0].setValue('alice')
    await inputs[1].setValue('AliceP7!2026')
    await wrapper.find('form').trigger('submit')
    await wrapper.find('form').trigger('submit')
    expect(mocks.login).toHaveBeenCalledOnce()
    pending.resolve()
    await flushPromises()
    expect(mocks.replace).toHaveBeenCalledWith('/')
    wrapper.unmount()
  })
})

describe('设置页写操作防重入', () => {
  it('保存资料与修改密码各自在途时只发一次', async () => {
    const profilePending = deferred<unknown>()
    const passwordPending = deferred<boolean>()
    mocks.updateProfile.mockReturnValue(profilePending.promise)
    mocks.changePassword.mockReturnValue(passwordPending.promise)
    const wrapper = mount(SettingsView, { global: globalStubs() })
    await flushPromises()

    const forms = wrapper.findAll('form')
    await forms[0].trigger('submit')
    await forms[0].trigger('submit')
    expect(mocks.updateProfile).toHaveBeenCalledOnce()

    await wrapper.get('[role="tab"]:last-child').trigger('click')
    const pwdInputs = forms[1].findAll('input')
    await pwdInputs[0].setValue('OldP7!2026')
    await pwdInputs[1].setValue('NewP7!2026')
    await pwdInputs[2].setValue('NewP7!2026')
    await forms[1].trigger('submit')
    await forms[1].trigger('submit')
    expect(mocks.changePassword).toHaveBeenCalledOnce()

    profilePending.resolve({ user: mocks.user })
    passwordPending.resolve(true)
    await flushPromises()
    wrapper.unmount()
  })
})
