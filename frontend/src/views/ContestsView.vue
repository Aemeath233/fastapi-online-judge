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

function registrationClass(row: ContestListItem): string {
  if (!row.registration) return 'reg-text'
  return row.registration.registered ? 'reg-text reg-text--ok' : 'reg-text'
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

function resetPhase(): void {
  filters.phase = ''
  search()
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
    <header class="page-head oj-stagger" style="--stagger: 0">
      <div>
        <h1 class="page-title">比赛</h1>
        <p>参加在线个人赛，查看实时榜单与提交记录。</p>
      </div>
    </header>

    <div class="toolbar oj-stagger" style="--stagger: 1">
      <el-select v-model="filters.phase" placeholder="全部阶段" class="select" @change="search">
        <el-option label="全部阶段" value="" />
        <el-option
          v-for="(label, value) in CONTEST_PHASE_LABELS"
          :key="value"
          :label="label"
          :value="value"
        />
      </el-select>
      <el-button :loading="loading" @click="search"><OjIcon name="rotate" :size="14" />刷新</el-button>
    </div>

    <div class="surface-shell oj-stagger" style="--stagger: 2">
      <div v-if="errorMessage" class="error-wrap">
        <el-alert
          type="error"
          :closable="false"
          :title="errorMessage"
        >
          <el-button size="small" @click="load">重试</el-button>
        </el-alert>
      </div>

      <el-table
        v-else-if="loading || items.length > 0"
        v-loading="loading"
        :data="items"
        row-key="id"
        class="table oj-table table-inner"
        @row-click="(row: ContestListItem) => router.push(`/contests/${row.id}`)"
      >
        <el-table-column prop="id" label="编号" width="84">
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
            <span class="phase-text" :class="row.phase">
              <span v-if="row.phase === 'running'" class="live-dot" aria-hidden="true" />
              <span v-else class="phase-dot" aria-hidden="true" />
              <span>{{ CONTEST_PHASE_LABELS[row.phase as ContestPhase] }}</span>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="开始" width="184">
          <template #default="{ row }">
            <span class="time-cell">{{ formatTime(row.start_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="结束" width="184">
          <template #default="{ row }">
            <span class="time-cell">{{ formatTime(row.end_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="problem_count" label="题数" width="82" align="right" />
        <el-table-column label="报名" width="116">
          <template #default="{ row }">
            <span :class="registrationClass(row)">
              {{ registrationLabel(row.registration) }}
            </span>
          </template>
        </el-table-column>
      </el-table>

      <div v-else class="oj-empty">
        <span class="oj-empty-icon" aria-hidden="true">
          <OjIcon name="trophy" :size="18" />
        </span>
        <p class="oj-empty-title">{{ filters.phase ? '当前阶段暂无比赛' : '暂无比赛安排' }}</p>
        <p class="oj-empty-desc">比赛发布后会展示在这里，可以先前往题库或精选题单练习。</p>
        <div class="oj-empty-actions">
          <el-button v-if="filters.phase" @click="resetPhase">查看全部阶段</el-button>
          <router-link to="/problems" class="oj-button oj-button--primary">前往题库</router-link>
        </div>
      </div>

      <div v-if="!errorMessage && total > 0" class="pager">
        <el-pagination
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
    </div>
  </section>
</template>

<style scoped>
.surface-shell {
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}

.toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 14px;
}

.toolbar :deep(.el-button + .el-button) {
  margin-left: 0;
}

.toolbar :deep(.el-button > span) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.select {
  width: 152px;
}

.error-wrap {
  padding: 16px;
}

.table {
  cursor: pointer;
}

.table-inner.el-table {
  border: 0;
  border-radius: 0;
  box-shadow: none;
}

.mono-cell {
  font-family: var(--mono);
  color: var(--muted);
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;
}

.time-cell {
  font-variant-numeric: tabular-nums;
  color: var(--muted);
  font-size: 0.85rem;
}

.title-link {
  color: var(--ink);
  text-decoration: none;
  font-weight: 450;
}

.phase-text {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8125rem;
  font-weight: 500;
  color: var(--muted);
}

.phase-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
  opacity: 0.55;
}

.phase-text.running {
  color: var(--easy);
}

.phase-text.upcoming {
  color: var(--medium);
}

.phase-text.upcoming .phase-dot {
  opacity: 0.9;
}

.reg-text {
  font-size: 0.8125rem;
  color: var(--muted);
}

.reg-text--ok {
  color: var(--easy);
  font-weight: 500;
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
  display: flex;
  justify-content: flex-end;
  padding: 12px 16px;
  border-top: 1px solid var(--line);
}
</style>
