<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { ApiError } from '@/api/http'
import {
  STATE_LABELS,
  VERDICT_LABELS,
  listSubmissions,
  verdictType,
  type SubmissionSummary,
} from '@/api/submissions'
import { getLanguages, type Language } from '@/api/users'
import { useAuthStore } from '@/stores/auth'

const loading = ref(false)
const route = useRoute()
const auth = useAuthStore()
const mine = computed(() => route.query.mine === '1')
const errorMessage = ref('')
const items = ref<SubmissionSummary[]>([])
const total = ref(0)
const languages = ref<Language[]>([])
let loadSeq = 0

const filters = reactive({
  problemId: '',
  username: '',
  language: '',
  verdict: '',
  page: 1,
  pageSize: 20,
})

const verdictOptions = ['AC', 'WA', 'CE', 'TLE', 'MLE', 'OLE', 'RE', 'SE']

async function loadLanguages(): Promise<void> {
  try {
    languages.value = (await getLanguages()).items
  } catch {
    languages.value = []
  }
}

async function load(): Promise<void> {
  const seq = ++loadSeq
  const session = auth.sessionGeneration
  const isCurrent = () => seq === loadSeq && session === auth.sessionGeneration
  if (mine.value && !auth.isAuthenticated) {
    loading.value = false
    errorMessage.value = '登录后可查看自己的提交。'
    return
  }
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await listSubmissions(
      {
        problem_id: filters.problemId.trim() || undefined,
        username: mine.value ? undefined : filters.username.trim() || undefined,
        language_key: filters.language || undefined,
        verdict: filters.verdict || undefined,
        page: filters.page,
        page_size: filters.pageSize,
        mine: mine.value,
      },
      { notifyUnauthorized: isCurrent },
    )
    if (!isCurrent()) return
    items.value = data.items
    total.value = data.total
  } catch (error) {
    if (isCurrent()) {
      errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
    }
  } finally {
    if (isCurrent()) loading.value = false
  }
}

function search(): void {
  filters.page = 1
  void load()
}

function reset(): void {
  filters.problemId = ''
  filters.username = ''
  filters.language = ''
  filters.verdict = ''
  search()
}

function formatTime(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function resource(row: SubmissionSummary): string {
  const cpu = row.cpu_ms === null ? '—' : `${row.cpu_ms} ms`
  const memory =
    row.memory_bytes === null ? '—' : `${(row.memory_bytes / 1024 / 1024).toFixed(1)} MiB`
  return `${cpu} / ${memory}`
}

watch(
  [mine, () => route.query.username, () => route.query.problem_id, () => auth.sessionGeneration],
  () => {
    items.value = []
    total.value = 0
    filters.page = 1
    filters.username = typeof route.query.username === 'string' ? route.query.username : ''
    filters.problemId = typeof route.query.problem_id === 'string' ? route.query.problem_id : ''
    void load()
  },
  { immediate: true },
)
onMounted(loadLanguages)
onBeforeUnmount(() => { loadSeq += 1 })
</script>

<template>
  <section class="submissions">
    <header class="head page-head">
      <h1 class="page-title">{{ mine ? (auth.isAdmin ? '我的测试提交' : '我的提交') : '提交记录' }}</h1>
      <div class="filters">
        <el-input v-model="filters.problemId" placeholder="题目 ID" clearable class="filter" />
        <el-input v-if="!mine" v-model="filters.username" placeholder="用户名" clearable class="filter" />
        <el-select v-model="filters.language" placeholder="语言" clearable class="filter">
          <el-option
            v-for="lang in languages"
            :key="lang.language_key"
            :label="lang.display_name"
            :value="lang.language_key"
          />
        </el-select>
        <el-select v-model="filters.verdict" placeholder="结果" clearable class="filter">
          <el-option
            v-for="verdict in verdictOptions"
            :key="verdict"
            :label="VERDICT_LABELS[verdict]"
            :value="verdict"
          />
        </el-select>
        <el-button type="primary" @click="search">筛选</el-button>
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
      <el-button size="small" @click="load">重试</el-button>
    </el-alert>

    <el-table v-loading="loading" :data="items" empty-text="暂无提交" class="table oj-table">
      <el-table-column label="#" width="90">
        <template #default="{ row }">
          <router-link :to="`/submissions/${row.id}`">#{{ row.id }}</router-link>
        </template>
      </el-table-column>
      <el-table-column label="题目">
        <template #default="{ row }">
          <router-link :to="`/problems/${row.problem.slug}`">{{ row.problem.title }}</router-link>
        </template>
      </el-table-column>
      <el-table-column label="用户" width="120">
        <template #default="{ row }">
          <span v-if="mine && auth.isAdmin">{{ row.user.nickname }}</span>
          <router-link v-else :to="`/users/${row.user.username}`">{{ row.user.nickname }}</router-link>
        </template>
      </el-table-column>
      <el-table-column label="语言" width="100">
        <template #default="{ row }">{{ row.language_key }}</template>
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

    <div class="pager">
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
.head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
}

.head h2 {
  margin: 0;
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
  margin: 12px 0;
}

.table {
  margin-top: 16px;
  background: #fff;
}

.table :deep(a) {
  color: #165dff;
  text-decoration: none;
}

.pager {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
</style>
