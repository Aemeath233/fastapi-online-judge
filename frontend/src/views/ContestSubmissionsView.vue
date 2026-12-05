<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import {
  listContestSubmissions,
  type ContestSubmissionSummary,
} from '@/api/contests'
import { ApiError } from '@/api/http'
import { STATE_LABELS, VERDICT_LABELS, verdictType } from '@/api/submissions'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const store = useAuthStore()

const loading = ref(false)
const errorMessage = ref('')
const items = ref<ContestSubmissionSummary[]>([])
const total = ref(0)
const isAdmin = computed(() => store.isAdmin)
const problemLabel = computed(() => typeof route.query.problem_label === 'string' ? route.query.problem_label : undefined)
let appliedUsername = ''
let pending: AbortController | undefined

const filters = reactive({
  username: '',
  page: 1,
  pageSize: 20,
})

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function resource(row: ContestSubmissionSummary): string {
  const cpu = row.cpu_ms === null ? '—' : `${row.cpu_ms} ms`
  const memory =
    row.memory_bytes === null ? '—' : `${(row.memory_bytes / 1024 / 1024).toFixed(1)} MiB`
  return `${cpu} / ${memory}`
}

async function load(): Promise<void> {
  const id = String(route.params.id ?? '')
  if (!id) return
  pending?.abort()
  const request = new AbortController()
  pending = request
  const generation = store.sessionGeneration
  const userId = store.user?.id
  const ownsResponse = () => pending === request && !request.signal.aborted &&
    route.params.id === id && store.sessionGeneration === generation && store.user?.id === userId
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await listContestSubmissions(id, {
      page: filters.page,
      page_size: filters.pageSize,
      username: isAdmin.value ? appliedUsername || undefined : undefined,
      problem_label: problemLabel.value,
    }, { signal: request.signal, notifyUnauthorized: ownsResponse })
    if (!ownsResponse()) return
    items.value = data.items
    total.value = data.total
  } catch (error) {
    if (!ownsResponse()) return
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (ownsResponse()) loading.value = false
  }
}

function search(): void {
  appliedUsername = filters.username.trim()
  filters.page = 1
  void load()
}

function reset(): void {
  filters.username = ''
  search()
}

watch(
  [() => route.params.id, problemLabel, () => store.user?.id, () => store.sessionGeneration],
  () => {
    pending?.abort()
    items.value = []
    total.value = 0
    reset()
  },
  { immediate: true },
)

onBeforeUnmount(() => pending?.abort())
</script>

<template>
  <section class="contest-submissions">
    <header class="head">
      <div>
        <h2>{{ problemLabel ? `题目 ${problemLabel} 的提交` : '比赛提交' }}</h2>
        <p class="meta">
          比赛 ID：{{ route.params.id }} · 仅显示本人提交
          <span v-if="isAdmin">（管理员可按用户名查询）</span>
        </p>
      </div>
      <div class="filters">
        <el-input
          v-if="isAdmin"
          v-model="filters.username"
          placeholder="用户名"
          clearable
          class="filter"
          @keyup.enter="search"
        />
        <el-button type="primary" :loading="loading" @click="search">刷新</el-button>
        <el-button @click="reset">重置</el-button>
      </div>
    </header>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    >
      <div class="alert-actions">
        <el-button size="small" @click="load">重试</el-button>
        <el-button size="small" @click="$router.push(`/contests/${route.params.id}`)">
          返回比赛
        </el-button>
      </div>
    </el-alert>

    <el-table v-else v-loading="loading" :data="items" empty-text="暂无提交" class="oj-table">
      <el-table-column label="#" width="100">
        <template #default="{ row }">
          <router-link :to="`/contests/${route.params.id}/submissions/${row.id}`">
            #{{ row.id }}
          </router-link>
        </template>
      </el-table-column>
      <el-table-column label="题目" min-width="200">
        <template #default="{ row }">
          <router-link
            v-if="row.contest_label"
            :to="`/contests/${route.params.id}/problems/${row.contest_label}`"
          >
            {{ row.contest_label }}. {{ row.problem.title }}
          </router-link>
          <span v-else>{{ row.problem.title }}</span>
        </template>
      </el-table-column>
      <el-table-column label="用户" width="130">
        <template #default="{ row }">
          <router-link :to="`/users/${row.user.username}`">{{ row.user.nickname }}</router-link>
        </template>
      </el-table-column>
      <el-table-column label="语言" width="100">
        <template #default="{ row }">{{ row.language_key }}</template>
      </el-table-column>
      <el-table-column label="类型" width="100">
        <template #default="{ row }">
          <el-tag v-if="!row.is_official" type="warning" size="small">测试提交</el-tag>
          <span v-else>正式</span>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">{{ STATE_LABELS[row.state] ?? row.state }}</template>
      </el-table-column>
      <el-table-column label="结果" width="110">
        <template #default="{ row }">
          <el-tag :type="verdictType(row.verdict)" size="small">
            {{ row.verdict ? VERDICT_LABELS[row.verdict] ?? row.verdict : '—' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="资源" width="150">
        <template #default="{ row }">{{ resource(row) }}</template>
      </el-table-column>
      <el-table-column label="提交时间" width="180">
        <template #default="{ row }">{{ formatTime(row.submitted_at) }}</template>
      </el-table-column>
    </el-table>

    <div v-if="!errorMessage" class="pager">
      <el-pagination
        background
        layout="total, sizes, prev, pager, next"
        :total="total"
        :current-page="filters.page"
        :page-size="filters.pageSize"
        :page-sizes="[10, 20, 50]"
        @current-change="
          (page: number) => {
            filters.page = page
            void load()
          }
        "
        @size-change="
          (size: number) => {
            filters.pageSize = size
            filters.page = 1
            void load()
          }
        "
      />
    </div>
  </section>
</template>

<style scoped>
.contest-submissions {
  padding-top: 8px;
}

.head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 16px;
}

.head h2 {
  margin: 0 0 6px;
}

.meta {
  margin: 0;
  font-size: 13px;
  color: #4e5969;
}

.filters {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.filter {
  width: 150px;
}

.state {
  margin-bottom: 12px;
}

.alert-actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}

.pager {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
</style>
