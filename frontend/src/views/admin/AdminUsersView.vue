<script setup lang="ts">
import { onBeforeUnmount, onMounted, watch } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'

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
  () => [store.isAuthenticated, store.user?.id, store.user?.role] as const,
  (current, previous) => {
    const sessionChanged =
      previous[0] && (current[1] !== previous[1] || current[2] !== previous[2])
    if (!current[0] || sessionChanged) deactivate()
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
  <section v-loading="loading" class="admin-users">
    <header class="head">
      <div>
        <h2>账号管理</h2>
        <p class="hint">按用户名搜索、禁用或启用账号，并发放一次性密码重置凭据。</p>
      </div>
    </header>

    <div class="toolbar">
      <el-input
        v-model="filters.q"
        maxlength="32"
        clearable
        placeholder="按用户名搜索"
        class="search"
        @keyup.enter="search"
        @clear="clearSearch"
      />
      <el-button type="primary" @click="search">搜索</el-button>
      <el-button @click="clearSearch">清空</el-button>
    </div>

    <div v-if="errorMessage" class="error-state">
      <span>{{ errorMessage }}</span>
      <el-button size="small" @click="load">重试</el-button>
    </div>

    <el-table v-if="items.length > 0" :data="items" class="table">
      <el-table-column prop="username" label="用户名" min-width="120" />
      <el-table-column prop="nickname" label="昵称" min-width="120" />
      <el-table-column label="角色" width="100">
        <template #default="{ row }">
          {{ row.role === 'admin' ? '管理员' : '普通用户' }}
        </template>
      </el-table-column>
      <el-table-column label="状态" width="110">
        <template #default="{ row }">
          <el-tag :type="row.status === 'active' ? 'success' : 'danger'">
            {{ row.status === 'active' ? '正常' : '已禁用' }}
          </el-tag>
          <el-tag v-if="isSelf(row)" type="info" class="self-tag">当前账号</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="注册时间" min-width="170">
        <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" min-width="240">
        <template #default="{ row }">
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
        </template>
      </el-table-column>
    </el-table>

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
      width="560px"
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

.head h2 {
  margin: 0 0 4px;
  font-size: 22px;
}

.hint {
  margin: 0;
  color: #4e5969;
  font-size: 14px;
}

.toolbar {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}

.search {
  max-width: 320px;
}

.error-state {
  display: flex;
  gap: 12px;
  align-items: center;
  color: #cb2634;
  font-size: 14px;
}

.table {
  width: 100%;
}

.self-tag {
  margin-left: 6px;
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
  color: #4e5969;
  font-size: 13px;
  line-height: 1.6;
}
</style>
