<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import {
  CONTEST_PHASE_LABELS,
  listContests,
  registrationLabel,
  type ContestListItem,
  type ContestPhase,
} from '@/api/contests'
import { ApiError } from '@/api/http'

import { useLatestRead } from '@/composables/latestRead'

const router = useRouter()

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const loading = ref(false)
const errorMessage = ref('')
const items = ref<ContestListItem[]>([])
const total = ref(0)

const filters = reactive<{
  phase: ContestPhase | ''
  page: number
  pageSize: number
}>({ phase: '', page: 1, pageSize: 20 })

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function registrationType(row: ContestListItem): 'success' | 'info' | 'warning' {
  if (!row.registration) return 'info'
  return row.registration.registered ? 'success' : 'info'
}

const listRequest = useLatestRead()

async function load(): Promise<void> {
  const generation = auth.sessionGeneration
  const { current, options } = listRequest.begin(() => auth.sessionGeneration === generation)
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await listContests({
      phase: filters.phase || undefined,
      page: filters.page,
      page_size: filters.pageSize,
    }, options)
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
  filters.page = 1
  void load()
}

function onPageChange(page: number): void {
  filters.page = page
  void load()
}

watch([() => auth.user?.id, () => auth.sessionGeneration], () => {
  items.value = []
  total.value = 0
  filters.page = 1
  void load()
}, { immediate: true })
</script>

<template>
  <section class="contests">
    <header class="head page-head">
      <h1 class="page-title">比赛</h1>
      <div class="filters">
        <el-select v-model="filters.phase" placeholder="阶段" class="select" @change="search">
          <el-option label="全部阶段" value="" />
          <el-option
            v-for="(label, value) in CONTEST_PHASE_LABELS"
            :key="value"
            :label="label"
            :value="value"
          />
        </el-select>
        <el-button type="primary" :loading="loading" @click="search">刷新</el-button>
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

    <el-table
      v-else
      v-loading="loading"
      :data="items"
      row-key="id"
      :empty-text="filters.phase ? '这个阶段暂无比赛' : '暂无比赛'"
      class="table oj-table"
      @row-click="(row: ContestListItem) => router.push(`/contests/${row.id}`)"
    >
      <el-table-column prop="id" label="#" width="70" />
      <el-table-column label="比赛" min-width="240">
        <template #default="{ row }">
          <router-link :to="`/contests/${row.id}`" class="title-link">{{ row.title }}</router-link>
        </template>
      </el-table-column>
      <el-table-column label="阶段" width="100">
        <template #default="{ row }">
          <el-tag
            size="small"
            :type="row.phase === 'running' ? 'success' : row.phase === 'upcoming' ? 'warning' : 'info'"
          >
            {{ CONTEST_PHASE_LABELS[row.phase as ContestPhase] }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="开始" width="180">
        <template #default="{ row }">{{ formatTime(row.start_at) }}</template>
      </el-table-column>
      <el-table-column label="结束" width="180">
        <template #default="{ row }">{{ formatTime(row.end_at) }}</template>
      </el-table-column>
      <el-table-column prop="problem_count" label="题目数" width="90" />
      <el-table-column label="报名" width="110">
        <template #default="{ row }">
          <el-tag size="small" :type="registrationType(row)" effect="plain">
            {{ registrationLabel(row.registration) }}
          </el-tag>
        </template>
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
        @current-change="onPageChange"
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
.contests {
  padding-top: 8px;
}

.head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.head h2 {
  margin: 0 0 6px;
}

.filters {
  display: flex;
  align-items: center;
  gap: 8px;
}

.select {
  width: 140px;
}

.state {
  margin-bottom: 12px;
}

.table {
  background: #fff;
  cursor: pointer;
}

.title-link {
  color: #165dff;
  text-decoration: none;
  font-weight: 500;
}

.pager {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
</style>
