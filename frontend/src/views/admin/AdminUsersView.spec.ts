import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'

import { useAuthStore } from '@/stores/auth'
import AdminUsersView from '@/views/admin/AdminUsersView.vue'

const mocks = vi.hoisted(() => ({
  list: vi.fn(),
  disable: vi.fn(),
  enable: vi.fn(),
  issue: vi.fn(),
  confirm: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
}))

vi.mock('@/api/adminUsers', () => ({
  listAdminUsers: mocks.list,
  disableUser: mocks.disable,
  enableUser: mocks.enable,
  issueResetCredentials: mocks.issue,
}))

vi.mock('element-plus', () => ({
  ElMessage: {
    success: mocks.success,
    error: mocks.error,
    info: mocks.info,
  },
  ElMessageBox: { confirm: mocks.confirm },
}))

vi.mock('vue-router', () => ({
  onBeforeRouteLeave: vi.fn(),
}))

const ElTableStub = defineComponent({
  props: { data: { type: Array, default: () => [] } },
  template: `
    <div class="table">
      <div v-for="row in data" :key="row.id" class="row">{{ row.username }}</div>
      <slot />
    </div>
  `,
})

const ElButtonStub = defineComponent({
  emits: ['click'],
  template: '<button @click="$emit(\'click\')"><slot /></button>',
})

const ElEmptyStub = defineComponent({
  props: { description: String },
  template: '<div class="empty">{{ description }}</div>',
})

const ElInputStub = defineComponent({
  props: { modelValue: { type: String, default: '' } },
  emits: ['update:modelValue'],
  template: '<input :value="modelValue" />',
})

function row(username = 'alice') {
  return {
    id: '2',
    username,
    nickname: username,
    role: 'user' as const,
    status: 'active' as const,
    created_at: '2026-11-22T00:00:00.000Z',
  }
}

function page(items: ReturnType<typeof row>[]) {
  return { items, page: 1, page_size: 20, total: items.length }
}

function mountView() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useAuthStore()
  store.user = {
    id: '1',
    username: 'root',
    nickname: 'Root',
    role: 'admin',
    status: 'active',
    created_at: '2026-11-22T00:00:00.000Z',
  }
  store.csrfToken = 'csrf-1'
  store.sessionStatus = 'authenticated'
  return mount(AdminUsersView, {
    global: {
      plugins: [pinia],
      stubs: {
        'el-table': ElTableStub,
        'el-table-column': true,
        'el-button': ElButtonStub,
        'el-empty': ElEmptyStub,
        'el-input': ElInputStub,
        'el-tag': true,
        'el-pagination': true,
        'el-dialog': true,
        'el-form': true,
        'el-form-item': true,
        'el-alert': true,
        RouterLink: true,
      },
      directives: { loading: {} },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('AdminUsersView 首屏', () => {
  it('直接挂载即请求第一页并展示账号，无需点击搜索', async () => {
    mocks.list.mockResolvedValue(page([row()]))
    const wrapper = mountView()
    await flushPromises()

    expect(mocks.list).toHaveBeenCalledTimes(1)
    expect(mocks.list).toHaveBeenCalledWith({ page: 1, page_size: 20, q: undefined })
    expect(wrapper.text()).toContain('alice')
    wrapper.unmount()
  })

  it('首屏失败展示重试入口，重试后显示列表', async () => {
    mocks.list.mockRejectedValueOnce(new Error('network down')).mockResolvedValueOnce(page([row()]))
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.text()).toContain('网络错误，请稍后重试')
    const retry = wrapper.findAll('button').find((item) => item.text() === '重试')
    expect(retry).toBeTruthy()
    await retry!.trigger('click')
    await flushPromises()

    expect(mocks.list).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('alice')
    wrapper.unmount()
  })
})
