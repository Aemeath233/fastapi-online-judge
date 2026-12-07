// @vitest-environment jsdom
/** 个人设置页：分组切换、扩展资料保存、外观与编辑器偏好、活跃会话管理。 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, reactive } from 'vue'

import SettingsView from '@/views/SettingsView.vue'

const mocks = vi.hoisted(() => ({
  updateProfile: vi.fn(),
  changePassword: vi.fn(),
  getActiveSessions: vi.fn(),
  revokeOtherSessions: vi.fn(),
  revokeSession: vi.fn(),
  getLanguages: vi.fn(),
  setTheme: vi.fn(),
  updateEditorPreferences: vi.fn(),
  success: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
  push: vi.fn(),
}))

const storeState = reactive({
  user: {
    id: '10',
    username: 'alice',
    nickname: 'Alice',
    role: 'user' as const,
    status: 'active' as const,
    created_at: '2026-11-06T00:00:00.000Z',
    bio: '原签名',
    organization: '计算机学院',
    website: 'https://github.com/alice',
    default_language: 'cpp17',
    avatar_color: 'sky' as const,
  },
  sessionGeneration: 1,
  isAuthenticated: true,
  isAdmin: false,
  updateProfile: mocks.updateProfile,
  changePassword: mocks.changePassword,
  write: async <T>(fn: (csrf: string) => Promise<T>) => fn('csrf-token'),
})

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => storeState,
}))

vi.mock('@/api/auth', () => ({
  getEmailStatus: async () => ({ verification_required: false, available: false }),
  getVerifiedEmail: async () => ({ email: 'alice@example.com', verified_at: '2026-12-01T00:00:00.000Z' }),
  getActiveSessions: mocks.getActiveSessions,
  revokeOtherSessions: mocks.revokeOtherSessions,
  revokeSession: mocks.revokeSession,
}))

vi.mock('@/api/users', () => ({
  getLanguages: mocks.getLanguages,
}))

vi.mock('@/composables/theme', async () => {
  const { ref, computed } = await vi.importActual<typeof import('vue')>('vue')
  const siteTheme = ref<'system' | 'light' | 'dark'>('light')
  return {
    siteTheme,
    resolvedTheme: computed(() => (siteTheme.value === 'dark' ? 'dark' : 'light')),
    setTheme: (next: 'system' | 'light' | 'dark') => {
      siteTheme.value = next
      mocks.setTheme(next)
    },
  }
})

vi.mock('@/composables/editorPreferences', async () => {
  const { shallowRef } = await vi.importActual<typeof import('vue')>('vue')
  const editorPreferences = shallowRef({ fontSize: 14, tabSize: 4, wrap: true, theme: 'site' })
  return {
    editorPreferences,
    updateEditorPreferences: (changes: Record<string, unknown>) => {
      editorPreferences.value = { ...editorPreferences.value, ...changes }
      mocks.updateEditorPreferences(changes)
    },
  }
})

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: mocks.push }),
}))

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
  props: { label: { type: String, default: '' } },
  template: '<div class="form-item"><label>{{ label }}</label><slot /></div>',
})

const ElInputStub = defineComponent({
  props: { modelValue: { type: String, default: '' }, disabled: Boolean, type: { type: String, default: 'text' } },
  emits: ['update:modelValue'],
  template:
    '<textarea v-if="type === \'textarea\'" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />' +
    '<input v-else :value="modelValue" :disabled="disabled" @input="$emit(\'update:modelValue\', $event.target.value)" />',
})

const ElButtonStub = defineComponent({
  props: { nativeType: { type: String, default: 'button' }, disabled: Boolean },
  emits: ['click'],
  template: '<button :type="nativeType" :disabled="disabled" @click="$emit(\'click\', $event)"><slot /></button>',
})

const ElSelectStub = defineComponent({
  props: { modelValue: { type: String, default: '' } },
  emits: ['update:modelValue'],
  template: '<select :value="modelValue" @change="$emit(\'update:modelValue\', $event.target.value)"><slot /></select>',
})

function mountSettings() {
  return mount(SettingsView, {
    global: {
      stubs: {
        'el-form': ElFormStub,
        'el-form-item': ElFormItemStub,
        'el-input': ElInputStub,
        'el-button': ElButtonStub,
        'el-select': ElSelectStub,
        'el-option': defineComponent({
          props: { label: String, value: String },
          template: '<option :value="value">{{ label }}</option>',
        }),
        'el-switch': defineComponent({
          props: { modelValue: Boolean },
          emits: ['update:modelValue'],
          template: '<input type="checkbox" :checked="modelValue" @change="$emit(\'update:modelValue\', $event.target.checked)" />',
        }),
        'el-card': { template: '<section class="card"><slot name="header" /><slot /></section>' },
        'el-alert': true,
        RouterLink: { props: ['to'], template: '<a><slot /></a>' },
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  mocks.getLanguages.mockResolvedValue({
    items: [
      { language_key: 'cpp17', display_name: 'C++17', environment_version: 'g++ 13', enabled: true },
      { language_key: 'python3', display_name: 'Python 3', environment_version: 'Python 3.12', enabled: true },
    ],
  })
  mocks.getActiveSessions.mockResolvedValue({
    items: [
      {
        id: '101',
        created_at: '2026-12-07T01:00:00.000Z',
        last_seen_at: '2026-12-07T02:00:00.000Z',
        expires_at: '2026-12-14T01:00:00.000Z',
        is_current: true,
      },
      {
        id: '99',
        created_at: '2026-12-06T10:00:00.000Z',
        last_seen_at: '2026-12-06T11:00:00.000Z',
        expires_at: '2026-12-13T10:00:00.000Z',
        is_current: false,
      },
    ],
    total: 2,
  })
})

describe('SettingsView', () => {
  it('展示侧栏名片、不含本地草稿管理，并可保存扩展个人资料', async () => {
    mocks.updateProfile.mockResolvedValue({ user: { ...storeState.user, avatar_color: 'emerald', bio: '新简介' } })
    const wrapper = mountSettings()
    await flushPromises()

    expect(wrapper.text()).toContain('Alice')
    expect(wrapper.text()).toContain('@alice')
    expect(wrapper.text()).toContain('已绑定邮箱')
    expect(wrapper.text()).not.toContain('草稿')

    await wrapper.get('button[aria-label="头像配色：青翠绿"]').trigger('click')
    await wrapper.get('textarea').setValue('新简介')
    await wrapper.findAll('form')[0].trigger('submit')
    await flushPromises()

    expect(mocks.updateProfile).toHaveBeenCalledWith({
      nickname: 'Alice',
      bio: '新简介',
      organization: '计算机学院',
      website: 'https://github.com/alice',
      avatar_color: 'emerald',
    })
    expect(mocks.success).toHaveBeenCalledWith('个人资料已保存')
    wrapper.unmount()
  })

  it('支持切换外观与编辑器偏好及保存默认编程语言', async () => {
    mocks.updateProfile.mockResolvedValue({ user: { ...storeState.user, default_language: 'python3' } })
    const wrapper = mountSettings()
    await flushPromises()

    const tabs = wrapper.findAll('[role="tab"]')
    await tabs[1].trigger('click')
    await wrapper.findAll('.theme-card')[2].trigger('click')
    expect(mocks.setTheme).toHaveBeenCalledWith('dark')

    await wrapper.get('select').setValue('python3')
    await wrapper.findAll('button').find((b) => b.text().includes('保存默认语言'))!.trigger('click')
    await flushPromises()
    expect(mocks.updateProfile).toHaveBeenCalledWith({ default_language: 'python3' })

    await wrapper.findAll('.seg-btn').find((b) => b.text() === '16px')!.trigger('click')
    expect(mocks.updateEditorPreferences).toHaveBeenCalledWith({ fontSize: 16 })
    wrapper.unmount()
  })

  it('在安全页展示活跃会话并支持下线其他设备', async () => {
    mocks.revokeOtherSessions.mockResolvedValue({ revoked: 1 })
    const wrapper = mountSettings()
    await flushPromises()

    await wrapper.findAll('[role="tab"]')[2].trigger('click')
    expect(wrapper.text()).toContain('活跃登录会话（2）')
    expect(wrapper.text()).toContain('当前设备')
    expect(wrapper.findAll('.session-row')).toHaveLength(2)

    await wrapper.findAll('button').find((b) => b.text().includes('下线其他设备'))!.trigger('click')
    await flushPromises()

    expect(mocks.revokeOtherSessions).toHaveBeenCalledWith('csrf-token', expect.any(Object))
    expect(wrapper.findAll('.session-row')).toHaveLength(1)
    expect(mocks.success).toHaveBeenCalledWith('已下线 1 个其他设备会话')
    wrapper.unmount()
  })
})
