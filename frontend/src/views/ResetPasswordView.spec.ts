import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'

import { ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'
import ResetPasswordView from '@/views/ResetPasswordView.vue'

const mocks = vi.hoisted(() => ({
  resetPassword: vi.fn(),
  push: vi.fn(),
  success: vi.fn(),
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ resetPassword: mocks.resetPassword }),
}))

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: mocks.push }),
}))

vi.mock('element-plus', () => ({
  ElMessage: { success: mocks.success },
}))

const ElAlertStub = defineComponent({
  props: { title: String },
  template: '<div class="alert">{{ title }}</div>',
})

const ElInputStub = defineComponent({
  props: {
    modelValue: { type: String, default: '' },
    type: { type: String, default: 'text' },
  },
  emits: ['update:modelValue'],
  template: `
    <textarea
      v-if="type === 'textarea'"
      :value="modelValue"
      @input="$emit('update:modelValue', $event.target.value)"
    />
    <input
      v-else
      :type="type"
      :value="modelValue"
      @input="$emit('update:modelValue', $event.target.value)"
    />
  `,
})

const ElFormStub = defineComponent({
  emits: ['submit'],
  template: '<form @submit.prevent="$emit(\'submit\', $event)"><slot /></form>',
})

const ElButtonStub = defineComponent({
  props: { loading: Boolean },
  template: '<button type="submit"><slot /></button>',
})

function mountView() {
  setActivePinia(createPinia())
  return mount(ResetPasswordView, {
    global: {
      stubs: {
        'el-alert': ElAlertStub,
        'el-input': ElInputStub,
        'el-form': ElFormStub,
        'el-form-item': { template: '<div><slot /></div>' },
        'el-button': ElButtonStub,
        RouterLink: { props: ['to'], template: '<a><slot /></a>' },
      },
    },
  })
}

async function fillAndSubmit(
  wrapper: ReturnType<typeof mountView>,
  token: string,
  password: string,
  confirm = password,
) {
  await wrapper.find('textarea').setValue(token)
  const inputs = wrapper.findAll('input')
  await inputs[0].setValue(password)
  await inputs[1].setValue(confirm)
  await wrapper.find('form').trigger('submit')
  await flushPromises()
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.resetPassword.mockResolvedValue(undefined)
})

describe('ResetPasswordView', () => {
  it('两次新密码不一致时只在前端提示，不调用接口', async () => {
    const wrapper = mountView()
    await fillAndSubmit(wrapper, 't'.repeat(16), 'new-password-1', 'new-password-2')

    expect(mocks.resetPassword).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('两次输入的新密码不一致')
    wrapper.unmount()
  })

  it('422 凭据错误保留输入并展示服务端信息', async () => {
    mocks.resetPassword.mockRejectedValue(
      new ApiError({ code: 'VALIDATION_ERROR', message: '重置凭据无效或已过期' }, 422),
    )
    const wrapper = mountView()
    const token = 't'.repeat(16)
    await fillAndSubmit(wrapper, token, 'new-password-1')

    expect(wrapper.text()).toContain('重置凭据无效或已过期')
    expect((wrapper.find('textarea').element as HTMLTextAreaElement).value).toBe(token)
    expect(mocks.push).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('204 后清空表单、跳转登录并保留原始密码字符', async () => {
    const wrapper = mountView()
    await fillAndSubmit(wrapper, `  ${'t'.repeat(16)}  `, ' pass word 1 ', ' pass word 1 ')

    expect(mocks.resetPassword).toHaveBeenCalledWith('t'.repeat(16), ' pass word 1 ')
    expect(mocks.success).toHaveBeenCalled()
    expect(mocks.push).toHaveBeenCalledWith({ name: 'login' })
    expect((wrapper.find('textarea').element as HTMLTextAreaElement).value).toBe('')
    for (const input of wrapper.findAll('input')) {
      expect((input.element as HTMLInputElement).value).toBe('')
    }
    wrapper.unmount()
  })
})
