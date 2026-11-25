import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { defineComponent, reactive } from 'vue'

import EmailCodeFields from './EmailCodeFields.vue'

const requestCode = vi.hoisted(() => vi.fn())
vi.mock('@/api/auth', () => ({ requestEmailCode: requestCode }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => store }))

const store = reactive({
  sessionGeneration: 0,
  write: async <T>(fn: (csrf: string) => Promise<T>) => fn('csrf'),
})

function mountFields() {
  return mount(EmailCodeFields, {
    props: { purpose: 'register', modelValue: null },
    global: {
      stubs: {
        'el-form-item': { template: '<div><slot /></div>' },
        'el-input': defineComponent({
          props: ['modelValue'],
          emits: ['update:modelValue'],
          template: `<input :value="modelValue" @input="$emit('update:modelValue', $event.target.value)" />`,
        }),
        'el-button': { template: '<button type="button"><slot /></button>' },
      },
    },
  })
}

function mailResponse() {
  return { challenge_id: 'issued-id', resend_after_seconds: 60, expires_at: '2030-01-01T00:00:00Z' }
}

beforeEach(() => {
  requestCode.mockReset()
  store.sessionGeneration = 0
})

afterEach(() => {
  vi.useRealTimers()
})

it('连点只请求一次，拿到验证码挑战后按服务端冷却', async () => {
  vi.useFakeTimers()
  let resolve!: (value: ReturnType<typeof mailResponse>) => void
  requestCode.mockImplementation(() => new Promise((done) => { resolve = done }))
  const wrapper = mountFields()
  await wrapper.get('input[type=email]').setValue('alice@example.com')
  await wrapper.get('button').trigger('click')
  await wrapper.get('button').trigger('click')
  expect(requestCode).toHaveBeenCalledExactlyOnceWith('alice@example.com', 'register', 'csrf')
  resolve(mailResponse())
  await flushPromises()
  expect(wrapper.get('[role=status]').text()).toContain('已受理')
  expect(wrapper.get('button').text()).toContain('60 秒')
  await wrapper.get('input[autocomplete=one-time-code]').setValue('01234567')
  expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual([{
    email: 'alice@example.com', challenge_id: 'issued-id', code: '01234567',
  }])
  await vi.advanceTimersByTimeAsync(60_000)
  expect(wrapper.get('[role=status]').text()).toContain('现在可以重新发送')
  wrapper.unmount()
})

it.each(['email', 'session'])('换 %s 后丢弃迟到挑战', async (target) => {
  let resolve!: (value: ReturnType<typeof mailResponse>) => void
  requestCode.mockImplementation(() => new Promise((done) => { resolve = done }))
  const wrapper = mountFields()
  await wrapper.get('input[type=email]').setValue('alice@example.com')
  await wrapper.get('button').trigger('click')
  if (target === 'email') {
    await wrapper.get('input[type=email]').setValue('bob@example.com')
  } else {
    store.sessionGeneration += 1
  }
  resolve(mailResponse())
  await flushPromises()
  expect(wrapper.get('[role=status]').text()).toBe('')
  expect(wrapper.get('button').text()).toBe('发送验证码')
  await wrapper.get('input[autocomplete=one-time-code]').setValue('01234567')
  expect(wrapper.emitted('update:modelValue')).toBeUndefined()
  wrapper.unmount()
})
