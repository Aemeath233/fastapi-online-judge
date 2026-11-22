/** A10 管理员账号列表状态：搜索/分页、行内写操作与一次性凭据展示。 */

import { ElMessage, ElMessageBox } from 'element-plus'
import { reactive, ref } from 'vue'

import {
  disableUser,
  enableUser,
  issueResetCredentials,
  listAdminUsers,
  type AdminUser,
} from '@/api/adminUsers'
import { ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

export interface CredentialDisplay {
  username: string
  token: string
  expires_at: string
}

type PendingAction = { userId: string; action: 'status' | 'reset' }

export function useAdminUsers() {
  const store = useAuthStore()

  const items = ref<AdminUser[]>([])
  const total = ref(0)
  const loading = ref(false)
  const errorMessage = ref('')
  const filters = reactive({ q: '', page: 1, pageSize: 20 })

  // 列表请求序号：搜索/翻页后只允许最新响应更新列表。
  let loadSeq = 0

  async function load(): Promise<void> {
    const seq = ++loadSeq
    loading.value = true
    errorMessage.value = ''
    try {
      const data = await listAdminUsers({
        page: filters.page,
        page_size: filters.pageSize,
        q: filters.q.trim() || undefined,
      })
      if (seq !== loadSeq) return
      items.value = data.items
      total.value = data.total
    } catch (error) {
      if (seq !== loadSeq) return
      errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
    } finally {
      if (seq === loadSeq) loading.value = false
    }
  }

  function search(): void {
    filters.page = 1
    void load()
  }

  function clearSearch(): void {
    filters.q = ''
    filters.page = 1
    void load()
  }

  function onPageChange(page: number): void {
    filters.page = page
    void load()
  }

  function errorText(error: unknown, fallback: string): string {
    return error instanceof ApiError ? error.message : fallback
  }

  const pending = ref<PendingAction | null>(null)

  function isPending(userId: string, action?: 'status' | 'reset'): boolean {
    const current = pending.value
    if (!current || current.userId !== userId) return false
    return action === undefined || current.action === action
  }

  function isSelf(row: AdminUser): boolean {
    return store.user?.id === row.id
  }

  function updateStatus(userId: string, status: 'active' | 'disabled'): void {
    const row = items.value.find((item) => item.id === userId)
    if (row) row.status = status
  }

  async function toggleStatus(row: AdminUser): Promise<void> {
    if (pending.value) return
    const disabling = row.status === 'active'
    if (disabling && isSelf(row)) return
    try {
      await ElMessageBox.confirm(
        disabling
          ? `确定禁用账号「${row.username}」？该账号的所有会话将立即失效。`
          : `确定启用账号「${row.username}」？启用后该用户需要重新登录。`,
        disabling ? '禁用账号' : '启用账号',
        {
          type: 'warning',
          confirmButtonText: '确定',
          cancelButtonText: '取消',
        },
      )
    } catch {
      return
    }
    if (pending.value) return
    pending.value = { userId: row.id, action: 'status' }
    try {
      const result = await store.write((csrf) =>
        disabling ? disableUser(row.id, csrf) : enableUser(row.id, csrf),
      )
      updateStatus(result.user_id, result.status)
      ElMessage.success(
        disabling ? '账号已禁用，相关会话已失效' : '账号已启用，该用户需要重新登录',
      )
    } catch (error) {
      ElMessage.error(errorText(error, disabling ? '禁用失败，请重试' : '启用失败，请重试'))
    } finally {
      pending.value = null
    }
  }

  const credentialVisible = ref(false)
  const credential = ref<CredentialDisplay | null>(null)
  // 凭据请求序号：关闭弹窗、离页或会话失效后，迟到响应不得重新展示旧凭据。
  let credentialSeq = 0

  function clearCredential(): void {
    credentialSeq += 1
    credential.value = null
    credentialVisible.value = false
  }

  function onCredentialClosed(): void {
    clearCredential()
  }

  function onSessionChange(authenticated: boolean): void {
    if (!authenticated) clearCredential()
  }

  async function issueReset(row: AdminUser): Promise<void> {
    if (pending.value) return
    try {
      await ElMessageBox.confirm(
        `确定向账号「${row.username}」发放一次性重置凭据？凭据仅在下一步展示一次。`,
        '发放重置凭据',
        {
          type: 'warning',
          confirmButtonText: '发放',
          cancelButtonText: '取消',
        },
      )
    } catch {
      return
    }
    if (pending.value) return
    const seq = ++credentialSeq
    pending.value = { userId: row.id, action: 'reset' }
    try {
      const result = await store.write((csrf) => issueResetCredentials(row.id, csrf))
      if (seq !== credentialSeq || !store.isAuthenticated) return
      credential.value = {
        username: row.username,
        token: result.token,
        expires_at: result.expires_at,
      }
      credentialVisible.value = true
    } catch (error) {
      if (seq === credentialSeq && store.isAuthenticated) {
        ElMessage.error(errorText(error, '发放失败，请重试'))
      }
    } finally {
      if (isPending(row.id, 'reset')) pending.value = null
    }
  }

  async function copyCredential(): Promise<void> {
    const token = credential.value?.token
    if (!token) return
    try {
      await navigator.clipboard.writeText(token)
      ElMessage.success('凭据已复制')
    } catch {
      ElMessage.info('无法自动复制，请手动选取凭据后复制')
    }
  }

  return {
    items,
    total,
    loading,
    errorMessage,
    filters,
    load,
    search,
    clearSearch,
    onPageChange,
    pending,
    isPending,
    isSelf,
    toggleStatus,
    credential,
    credentialVisible,
    issueReset,
    clearCredential,
    onCredentialClosed,
    onSessionChange,
    copyCredential,
  }
}
