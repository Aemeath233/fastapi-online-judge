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

type PendingAction = { userId: string; action: 'status' | 'reset'; opId: number }

class OperationCancelled extends Error {}

export function useAdminUsers() {
  const store = useAuthStore()

  const items = ref<AdminUser[]>([])
  const total = ref(0)
  const loading = ref(false)
  const errorMessage = ref('')
  const filters = reactive({ q: '', page: 1, pageSize: 20 })
  // 已提交的搜索词：写入后的刷新只使用上次搜索，不读取尚未提交的输入。
  let appliedQuery = ''

  // 列表请求序号：搜索/翻页后只允许最新响应更新列表。
  let loadSeq = 0
  let loadRequest: AbortController | undefined
  // 页面生命周期：离页、卸载或管理员会话变化后，未发出的写操作作废。
  let lifecycleSeq = 0
  const active = ref(true)

  function isSessionActive(adminId: string | null): boolean {
    return (
      active.value &&
      store.isAuthenticated &&
      store.isAdmin &&
      store.user?.id === adminId
    )
  }

  async function load(): Promise<void> {
    if (!active.value) return
    const seq = ++loadSeq
    loadRequest?.abort()
    const request = new AbortController()
    loadRequest = request
    const generation = store.sessionGeneration
    const current = () => active.value && seq === loadSeq && generation === store.sessionGeneration
    loading.value = true
    errorMessage.value = ''
    try {
      const data = await listAdminUsers({
        page: filters.page,
        page_size: filters.pageSize,
        q: appliedQuery || undefined,
      }, { signal: request.signal, notifyUnauthorized: current })
      if (!current()) return
      items.value = data.items
      total.value = data.total
    } catch (error) {
      if (!current()) return
      errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
    } finally {
      if (current()) loading.value = false
    }
  }

  function search(): void {
    appliedQuery = filters.q.trim()
    filters.page = 1
    void load()
  }

  function clearSearch(): void {
    filters.q = ''
    appliedQuery = ''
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
  // 每次写操作独立标识：旧请求的 finally 不得清除恢复后新请求的 pending。
  let pendingSeq = 0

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
    const adminId = store.user?.id ?? null
    if (!isSessionActive(adminId)) return
    const lifecycle = lifecycleSeq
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
    if (pending.value || !isSessionActive(adminId) || lifecycle !== lifecycleSeq) return
    const opId = ++pendingSeq
    pending.value = { userId: row.id, action: 'status', opId }
    try {
      const result = await store.write((csrf) => {
        // 确认或获取 CSRF 期间离页/会话变化时，不再发出写请求。
        if (!isSessionActive(adminId) || lifecycle !== lifecycleSeq) {
          return Promise.reject(new OperationCancelled())
        }
        return disabling ? disableUser(row.id, csrf) : enableUser(row.id, csrf)
      })
      if (!isSessionActive(adminId) || lifecycle !== lifecycleSeq) return
      // 先保留已确认结果，再按当前已提交的搜索与页码重新读取，避免旧响应回退或页码错位。
      updateStatus(result.user_id, result.status)
      ElMessage.success(
        disabling ? '账号已禁用，相关会话已失效' : '账号已启用，该用户需要重新登录',
      )
      void load()
    } catch (error) {
      if (error instanceof OperationCancelled) return
      if (!isSessionActive(adminId) || lifecycle !== lifecycleSeq) return
      ElMessage.error(errorText(error, disabling ? '禁用失败，请重试' : '启用失败，请重试'))
    } finally {
      if (pending.value?.opId === opId) pending.value = null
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

  /** 离页、卸载或管理员会话变化：作废未发出的写操作和所有迟到响应。 */
  function deactivate(): void {
    active.value = false
    lifecycleSeq += 1
    // 作废当前列表请求，恢复后旧 GET 不得回填列表、总数、错误或 loading。
    loadSeq += 1
    loadRequest?.abort()
    loadRequest = undefined
    pending.value = null
    loading.value = false
    clearCredential()
  }

  /** 导航失败仍停留在本页：只恢复新的操作，不恢复已作废的请求或凭据。 */
  function reactivate(): void {
    active.value = true
  }

  function onSessionChange(authenticated: boolean): void {
    if (!authenticated) deactivate()
  }

  async function issueReset(row: AdminUser): Promise<void> {
    if (pending.value) return
    const adminId = store.user?.id ?? null
    if (!isSessionActive(adminId)) return
    const lifecycle = lifecycleSeq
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
    if (pending.value || !isSessionActive(adminId) || lifecycle !== lifecycleSeq) return
    const seq = ++credentialSeq
    const opId = ++pendingSeq
    pending.value = { userId: row.id, action: 'reset', opId }
    try {
      const result = await store.write((csrf) => {
        if (
          !isSessionActive(adminId) ||
          lifecycle !== lifecycleSeq ||
          seq !== credentialSeq
        ) {
          return Promise.reject(new OperationCancelled())
        }
        return issueResetCredentials(row.id, csrf)
      })
      if (
        !isSessionActive(adminId) ||
        lifecycle !== lifecycleSeq ||
        seq !== credentialSeq
      ) {
        return
      }
      credential.value = {
        username: row.username,
        token: result.token,
        expires_at: result.expires_at,
      }
      credentialVisible.value = true
    } catch (error) {
      if (error instanceof OperationCancelled) return
      if (
        isSessionActive(adminId) &&
        lifecycle === lifecycleSeq &&
        seq === credentialSeq
      ) {
        ElMessage.error(errorText(error, '发放失败，请重试'))
      }
    } finally {
      if (pending.value?.opId === opId) pending.value = null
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
    deactivate,
    reactivate,
    onSessionChange,
    copyCredential,
  }
}
