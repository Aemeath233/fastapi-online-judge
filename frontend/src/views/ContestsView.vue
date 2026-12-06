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
import OjIcon from '@/components/OjIcon.vue'
import { useLatestRead } from '@/composables/latestRead'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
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
    <header class="head page-head oj-stagger" style="--stagger: 0">
      <div class="head-title">
        <span class="head-icon" aria-hidden="true">
          <OjIcon name="trophy" :size="20" />
        </span>
        <div>
          <h1 class="page-title">比赛</h1>
          <p>参加在线个人赛，查看实时榜单与提交记录。</p>
        </div>
      </div>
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
        <el-button type="primary" :loading="loading" @click="search"><OjIcon name="rotate" :size="14" />刷新</el-button>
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
      class="table oj-table oj-stagger"
      style="--stagger: 1"
      @row-click="(row: ContestListItem) => router.push(`/contests/${row.id}`)"
    >
      <el-table-column prop="id" label="#" width="76">
        <template #default="{ row }">
          <span class="mono-cell">#{{ row.id }}</span>
        </template>
      </el-table-column>
      <el-table-column label="比赛" min-width="240">
        <template #default="{ row }">
          <router-link :to="`/contests/${row.id}`" class="title-link">{{ row.title }}</router-link>
        </template>
      </el-table-column>
      <el-table-column label="阶段" width="116">
        <template #default="{ row }">
          <span class="phase-pill" :class="row.phase">
            <span v-if="row.phase === 'running'" class="live-dot" aria-hidden="true" />
            <span>{{ CONTEST_PHASE_LABELS[row.phase as ContestPhase] }}</span>
          </span>
        </template>
      </el-table-column>
      <el-table-column label="开始" width="180">
        <template #default="{ row }">
          <span class="time-cell">{{ formatTime(row.start_at) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="结束" width="180">
        <template #default="{ row }">
          <span class="time-cell">{{ formatTime(row.end_at) }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="problem_count" label="题目数" width="90" />
      <el-table-column label="报名" width="116">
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
.head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 20px;
}

.head-title {
  display: flex;
  align-items: center;
  gap: 14px;
}

.head-icon {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: var(--accent-soft);
  border: 1px solid var(--easy-border);
  color: var(--accent-strong);
  flex-shrink: 0;
}

.filters {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-xs);
}

.filters :deep(.el-button > span) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.select {
  width: 140px;
}

.state {
  margin-bottom: 14px;
}

.table {
  cursor: pointer;
}

.mono-cell {
  font-family: var(--mono);
  color: var(--muted);
  font-size: 0.8125rem;
}

.time-cell {
  font-variant-numeric: tabular-nums;
  color: var(--muted);
  font-size: 0.85rem;
}

.title-link {
  color: var(--ink);
  text-decoration: none;
  font-weight: 650;
}

.phase-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 700;
  border: 1px solid var(--line);
  background: var(--subtle);
  color: var(--muted);
}

.phase-pill.running {
  background: var(--easy-bg);
  border-color: var(--easy-border);
  color: var(--easy);
}

.phase-pill.upcoming {
  background: var(--medium-bg);
  border-color: var(--medium-border);
  color: var(--medium);
}

.live-dot {
  position: relative;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--easy);
}

.live-dot::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: var(--easy);
  animation: oj-pulse-ring 1.8s infinite;
}

.pager {
  margin-top: 18px;
  display: flex;
  justify-content: flex-end;
}
</style>
