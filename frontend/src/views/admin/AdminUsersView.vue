<script setup lang="ts">
import { onBeforeUnmount, onMounted, watch } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'

import OjIcon from '@/components/OjIcon.vue'
import { useAdminUsers } from '@/composables/adminUsers'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const router = useRouter()
const {
  items,
  total,
  loading,
  errorMessage,
  filters,
  load,
  search,
  clearSearch,
  onPageChange,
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
  copyCredential,
} = useAdminUsers()

const removeAfterEach = router.afterEach((_to, from, failure) => {
  // 导航失败且仍停留在本页：恢复新操作，已作废的请求/凭据不恢复。
  if (failure && from.name === 'admin-users' && router.currentRoute.value.name === 'admin-users') {
    reactivate()
  }
})
const removeError = router.onError(() => {
  if (router.currentRoute.value.name === 'admin-users') reactivate()
})

onMounted(load)
watch(
  [() => store.isAdmin, () => store.user?.id, () => store.sessionGeneration],
  () => {
    deactivate()
    items.value = []
    total.value = 0
    if (store.isAdmin) {
      reactivate()
      clearSearch()
    }
  },
)
onBeforeRouteLeave(() => deactivate())
onBeforeUnmount(() => {
  removeAfterEach()
  removeError()
  deactivate()
})

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}
</script>

<template>
  <section v-loading="loading" class="admin-users oj-fade-up">
    <header class="head page-head">
      <div class="head-title">
        <h1 class="page-title"><OjIcon name="user" :size="20" />账号管理</h1>
        <p class="meta">查询站内用户、停用/启用账号并生成一次性密码重置凭据。</p>
      </div>
    </header>

    <div class="toolbar-panel">
      <div class="toolbar">
        <el-input
          v-model="filters.q"
          maxlength="32"
          clearable
          placeholder="按用户名搜索"
          @keyup.enter="search"
          @clear="clearSearch"
        />
        <el-button type="primary" class="oj-pressable" @click="search">搜索</el-button>
        <el-button @click="clearSearch">清空</el-button>
      </div>
    </div>

    <div v-if="errorMessage" class="error-state">
      <span>{{ errorMessage }}</span>
      <el-button size="small" @click="load">重试</el-button>
    </div>

    <div v-if="items.length > 0" class="accounts oj-fade-up">
      <table role="table" aria-label="账号列表">
        <thead>
          <tr>
            <th scope="col" class="account-col">用户名</th>
            <th scope="col">昵称</th>
            <th scope="col" class="role-col">角色</th>
            <th scope="col" class="status-col">状态</th>
            <th scope="col" class="time-col">注册时间</th>
            <th scope="col" class="action-col">操作</th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          <tr v-for="row in items" :key="row.id" role="row">
            <th scope="row" class="account-cell">
              <div class="account-identity">
                <span class="account-name" :title="row.username">{{ row.username }}</span>
                <span v-if="isSelf(row)" class="self-tag">当前账号</span>
              </div>
            </th>
            <td class="nickname-cell">
              <span class="mobile-label" aria-hidden="true">昵称</span>
              <span class="nickname" :title="row.nickname">{{ row.nickname }}</span>
            </td>
            <td class="role-cell">
              <span class="mobile-label" aria-hidden="true">角色</span>
              <span class="role-pill" :class="row.role === 'admin' ? 'role-pill--admin' : 'role-pill--user'">
                {{ row.role === 'admin' ? '管理员' : '普通用户' }}
              </span>
            </td>
            <td class="status-cell">
              <span class="mobile-label" aria-hidden="true">状态</span>
              <el-tag size="small" effect="plain" :type="row.status === 'active' ? 'success' : 'danger'">
                {{ row.status === 'active' ? '正常' : '已禁用' }}
              </el-tag>
            </td>
            <td class="time-cell">
              <span class="mobile-label" aria-hidden="true">注册时间</span>
              <time :datetime="row.created_at">{{ formatTime(row.created_at) }}</time>
            </td>
            <td class="actions-cell">
              <div class="row-actions">
                <el-button
                  v-if="row.status === 'active' && !isSelf(row)"
                  size="small"
                  type="danger"
                  plain
                  :disabled="isPending(row.id) && !isPending(row.id, 'status')"
                  :loading="isPending(row.id, 'status')"
                  @click="toggleStatus(row)"
                >
                  禁用
                </el-button>
                <el-button
                  v-else-if="row.status === 'disabled'"
                  size="small"
                  type="success"
                  plain
                  :disabled="isPending(row.id) && !isPending(row.id, 'status')"
                  :loading="isPending(row.id, 'status')"
                  @click="toggleStatus(row)"
                >
                  启用
                </el-button>
                <el-button
                  size="small"
                  :disabled="isPending(row.id) && !isPending(row.id, 'reset')"
                  :loading="isPending(row.id, 'reset')"
                  @click="issueReset(row)"
                >
                  发放重置凭据
                </el-button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <el-empty v-if="!loading && !errorMessage && items.length === 0" description="没有匹配的账号" />

    <el-pagination
      v-if="total > filters.pageSize"
      class="pager"
      layout="prev, pager, next, total"
      :current-page="filters.page"
      :page-size="filters.pageSize"
      :total="total"
      @current-change="onPageChange"
    />

    <el-dialog
      v-model="credentialVisible"
      title="一次性重置凭据"
      width="min(560px, calc(100vw - 32px))"
      @close="onCredentialClosed"
    >
      <template v-if="credential">
        <el-alert
          type="warning"
          :closable="false"
          show-icon
          title="凭据仅展示一次，请通过安全渠道转交用户；关闭后无法再次查看。"
        />
        <el-form label-position="top" class="credential-form">
          <el-form-item label="目标账号">
            <el-input :model-value="credential.username" disabled />
          </el-form-item>
          <el-form-item label="重置凭据">
            <el-input :model-value="credential.token" readonly class="credential-token" />
          </el-form-item>
          <el-form-item label="有效期至">
            <el-input :model-value="formatTime(credential.expires_at)" readonly />
          </el-form-item>
        </el-form>
        <p class="reset-hint">
          请让用户打开
          <router-link to="/reset-password" target="_blank">/reset-password</router-link>
          粘贴凭据并设置新密码。凭据成功使用后，该账号的所有旧会话都会失效。
        </p>
      </template>
      <template #footer>
        <el-button type="primary" @click="copyCredential">复制凭据</el-button>
        <el-button @click="clearCredential">关闭</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.admin-users {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.head {
  margin-bottom: 0;
}

.head-title .page-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 4px;
}

.meta {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
}

.toolbar-panel {
  padding: 14px 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-xs);
}

.toolbar {
  display: grid;
  grid-template-columns: minmax(0, 300px) auto auto;
  gap: 8px;
  align-items: center;
  justify-content: start;
}

.toolbar :deep(.el-button + .el-button),
.row-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.error-state {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 10px 14px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 14px;
}

.accounts {
  border: 1px solid var(--line);
  border-radius: var(--radius);
  overflow: hidden;
  background: var(--surface);
  box-shadow: var(--shadow-xs);
}

.accounts table {
  width: 100%;
  table-layout: fixed;
  border-collapse: collapse;
  font-size: 13px;
}

.accounts thead {
  background: var(--subtle);
  color: var(--muted);
}

.accounts th,
.accounts td {
  padding: 12px clamp(10px, 1.3vw, 16px);
  text-align: start;
  vertical-align: middle;
  overflow-wrap: anywhere;
}

.accounts tbody tr {
  border-top: 1px solid var(--line);
  transition: background-color 0.14s var(--ease-out);
}

.accounts tbody tr:hover {
  background: var(--subtle);
}

.account-col { width: 24%; }
.role-col { width: 12%; }
.status-col { width: 9%; }
.time-col { width: 174px; }
.action-col { width: 176px; }

.account-identity,
.row-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.account-name,
.nickname {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.account-name {
  font-weight: 600;
}

.nickname {
  display: block;
}

.role-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}

.role-pill--admin {
  background: var(--accent-soft);
  color: var(--accent-strong);
}

.role-pill--user {
  background: var(--subtle);
  color: var(--muted);
}

.self-tag {
  flex: none;
  padding: 2px 7px;
  border-radius: 5px;
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.time-cell time {
  color: var(--muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.row-actions {
  flex-wrap: wrap;
}

.mobile-label {
  display: none;
}

.pager {
  justify-content: flex-end;
}

.credential-form {
  margin-top: 16px;
}

.credential-token :deep(input) {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
}

.reset-hint {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.6;
}

@media (max-width: 880px) {
  .accounts {
    overflow: visible;
    border: 0;
    border-radius: 0;
    background: transparent;
  }

  .accounts thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }

  .accounts table,
  .accounts tbody {
    display: block;
  }

  .accounts tbody tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.3fr);
    gap: 10px 14px;
    padding: 14px 16px;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--surface);
  }

  .accounts tbody tr + tr {
    margin-top: 10px;
  }

  .accounts th,
  .accounts td {
    padding: 0;
  }

  .account-cell,
  .actions-cell {
    grid-column: 1 / -1;
  }

  .account-name {
    font-size: 14px;
  }

  .accounts .actions-cell {
    margin-top: 2px;
    padding-top: 10px;
    border-top: 1px solid var(--line);
  }

  .row-actions :deep(.el-button) {
    min-height: 36px;
  }

  .mobile-label {
    display: block;
    margin-bottom: 2px;
    color: var(--muted);
    font-size: 11px;
  }
}
</style>
