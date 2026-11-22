import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, inject } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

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

const ROW_KEY = Symbol('table-row')

const TableRowProvider = defineComponent({
  props: { row: { type: Object, required: true } },
  provide() {
    return { [ROW_KEY]: this.row }
  },
  template: '<div class="row"><span class="username">{{ row.username }}</span><slot /></div>',
})

const ElTableStub = defineComponent({
  components: { TableRowProvider },
  props: { data: { type: Array, default: () => [] } },
  template: `
    <div class="table">
      <TableRowProvider v-for="row in data" :key="row.id" :row="row">
        <slot />
      </TableRowProvider>
    </div>
  `,
})

const ElTableColumnStub = defineComponent({
  setup() {
    const row = inject<Record<string, unknown> | null>(ROW_KEY, null)
    return { row }
  },
  template: '<span><slot :row="row" /></span>',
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
  template:
    '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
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

async function mountView() {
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

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/users', name: 'admin-users', component: AdminUsersView },
      {
        path: '/broken',
        name: 'broken',
        component: () => Promise.reject(new Error('lazy load failed')),
      },
      { path: '/other', name: 'other', component: { template: '<div>other</div>' } },
    ],
  })
  await router.push('/admin/users')
  await router.isReady()
  const wrapper = mount({ template: '<router-view />' }, {
    global: {
      plugins: [pinia, router],
      stubs: {
        'el-table': ElTableStub,
        'el-table-column': ElTableColumnStub,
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
  return { wrapper, router }
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('AdminUsersView 首屏', () => {
  it('直接挂载即请求第一页并展示账号，无需点击搜索', async () => {
    mocks.list.mockResolvedValue(page([row()]))
    const { wrapper } = await mountView()
    await flushPromises()

    expect(mocks.list).toHaveBeenCalledTimes(1)
    expect(mocks.list).toHaveBeenCalledWith({ page: 1, page_size: 20, q: undefined })
    expect(wrapper.text()).toContain('alice')
    wrapper.unmount()
  })

  it('首屏失败展示重试入口，重试后显示列表', async () => {
    mocks.list.mockRejectedValueOnce(new Error('network down')).mockResolvedValueOnce(page([row()]))
    const { wrapper } = await mountView()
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

  it('导航懒加载失败仍留在本页，可重新搜索和新写操作', async () => {
    mocks.list.mockResolvedValue(page([row()]))
    mocks.confirm.mockResolvedValue('confirm')
    mocks.disable.mockResolvedValue({ user_id: '2', status: 'disabled' })
    const { wrapper, router } = await mountView()
    await flushPromises()
    expect(mocks.list).toHaveBeenCalledTimes(1)
    router.onError(() => undefined)

    await router.push('/broken').catch(() => undefined)
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('admin-users')

    const input = wrapper.find('input')
    await input.setValue('alice')
    const search = wrapper.findAll('button').find((item) => item.text() === '搜索')
    await search!.trigger('click')
    await flushPromises()
    expect(mocks.list).toHaveBeenCalledTimes(2)
    expect(mocks.list).toHaveBeenLastCalledWith({ page: 1, page_size: 20, q: 'alice' })

    const disable = wrapper.findAll('button').find((item) => item.text() === '禁用')
    expect(disable).toBeTruthy()
    await disable!.trigger('click')
    await flushPromises()
    expect(mocks.disable).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('成功离页后不再恢复本页操作', async () => {
    mocks.list.mockResolvedValue(page([row()]))
    const { wrapper, router } = await mountView()
    await flushPromises()

    await router.push('/other')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('other')
    expect(wrapper.text()).not.toContain('账号管理')
    wrapper.unmount()
  })
})
