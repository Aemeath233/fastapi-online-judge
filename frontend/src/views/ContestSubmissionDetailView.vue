<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import {
  getContestSubmission,
  getContestSubmissionSource,
  type ContestSubmissionDetail,
  type ContestSubmissionSummary,
} from '@/api/contests'
import { ApiError } from '@/api/http'
import {
  STATE_LABELS,
  VERDICT_LABELS,
  verdictType,
} from '@/api/submissions'
import OjIcon from '@/components/OjIcon.vue'
import { isResultAccessError, isSubmissionTerminal as isTerminal, useRunPolling } from '@/composables/runPolling'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const auth = useAuthStore()

const loading = ref(true)
const errorMessage = ref('')
const pollError = ref('')
const detail = ref<ContestSubmissionDetail | null>(null)
const summary = ref<ContestSubmissionSummary | null>(null)
const source = ref<string | null>(null)
const copiedSource = ref(false)
let copyTimer: ReturnType<typeof setTimeout> | undefined
let loadGeneration = 0
let disposed = false
let loadRequest: AbortController | undefined
let ownerSession: number | undefined
let ownerId: string | undefined

function isDetail(
  value: ContestSubmissionDetail | ContestSubmissionSummary,
): value is ContestSubmissionDetail {
  return 'current_run' in value
}

function isCurrentRoute(id: string, submissionId: string, generation: number): boolean {
  return (
    !disposed && ownerSession === auth.sessionGeneration && ownerId === auth.user?.id &&
    generation === loadGeneration &&
    String(route.params.id) === id &&
    String(route.params.submissionId) === submissionId
  )
}

const {
  start: startPoll,
  stop: stopPoll,
  dispose: disposePoll,
  polling,
} = useRunPolling<ContestSubmissionDetail | ContestSubmissionSummary>({
  fetcher: (signal) =>
    getContestSubmission(String(route.params.id), String(route.params.submissionId), { signal }),
  isTerminal,
  onData: (value) => {
    if (String(route.params.submissionId) !== String(value.id)) return
    if (value.contest_id && String(value.contest_id) !== String(route.params.id)) return
    pollError.value = ''
    if (isDetail(value)) {
      detail.value = value
      summary.value = null
      if (source.value === null && value.current_run.state !== 'QUEUED') {
        void loadSource(
          String(route.params.id),
          String(route.params.submissionId),
          loadGeneration,
        )
      }
    } else {
      summary.value = value
      detail.value = null
    }
    loading.value = false
  },
  onError: (error) => {
    loading.value = false
    if (
      error instanceof ApiError &&
      (error.code === 'AUTH_REQUIRED' || error.code === 'SESSION_EXPIRED')
    ) {
      stopPoll()
      errorMessage.value = '登录状态已失效，请重新登录后查看。'
      return
    }
    if (isResultAccessError(error)) {
      detail.value = null
      summary.value = null
      source.value = null
      loadGeneration += 1
      loadRequest?.abort()
      errorMessage.value = error.message
      return
    }
    pollError.value = error instanceof ApiError ? error.message : '网络波动，稍后重试…'
  },
})

const current = computed(() => detail.value?.current_run ?? null)
const effective = computed(() => detail.value?.effective_run ?? null)
const view = computed<ContestSubmissionDetail | ContestSubmissionSummary | null>(
  () => detail.value ?? summary.value,
)

async function loadSource(id: string, submissionId: string, generation: number): Promise<void> {
  try {
    const loaded = (await getContestSubmissionSource(id, submissionId, { signal: loadRequest?.signal })).source_code
    if (!isCurrentRoute(id, submissionId, generation)) return
    source.value = loaded
  } catch {
    if (isCurrentRoute(id, submissionId, generation)) source.value = null
  }
}

async function copySource(): Promise<void> {
  if (!source.value) return
  try {
    await navigator.clipboard.writeText(source.value)
    copiedSource.value = true
    clearTimeout(copyTimer)
    copyTimer = setTimeout(() => { copiedSource.value = false }, 1600)
    ElMessage.success('源码已复制')
  } catch {
    ElMessage.warning('复制失败，请手动复制')
  }
}

async function load(id: string, submissionId: string): Promise<void> {
  const generation = ++loadGeneration
  ownerSession = auth.sessionGeneration
  ownerId = auth.user?.id
  loadRequest?.abort()
  const request = new AbortController()
  loadRequest = request
  disposePoll()
  loading.value = true
  errorMessage.value = ''
  pollError.value = ''
  detail.value = null
  summary.value = null
  source.value = null
  try {
    const data = await getContestSubmission(id, submissionId, { signal: request.signal })
    if (!isCurrentRoute(id, submissionId, generation)) return
    if (isDetail(data)) {
      detail.value = data
      if (data.current_run.state !== 'QUEUED') void loadSource(id, submissionId, generation)
    } else {
      summary.value = data
    }
    loading.value = false
    if (!isTerminal(data)) startPoll()
  } catch (error) {
    if (!isCurrentRoute(id, submissionId, generation)) return
    loading.value = false
    errorMessage.value =
      error instanceof ApiError
        ? error.message
        : '网络错误，请稍后重试'
  }
}

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function resource(row: {
  cpu_ms?: number | null
  memory_bytes?: number | null
  max_cpu_ms?: number | null
  max_memory_bytes?: number | null
}): string {
  const cpuValue = 'cpu_ms' in row ? row.cpu_ms : row.max_cpu_ms
  const memoryValue = 'memory_bytes' in row ? row.memory_bytes : row.max_memory_bytes
  const cpu = cpuValue === null || cpuValue === undefined ? '—' : `${cpuValue} ms`
  const memory =
    memoryValue === null || memoryValue === undefined
      ? '—'
      : `${(memoryValue / 1024 / 1024).toFixed(1)} MiB`
  return `${cpu} / ${memory}`
}

function problemLink(value: ContestSubmissionDetail | ContestSubmissionSummary): string {
  const contestId = value.contest_id ?? String(route.params.id)
  if (value.contest_label) {
    return `/contests/${contestId}/problems/${value.contest_label}`
  }
  return `/problems/${value.problem.slug}`
}

watch(
  () => [route.params.id, route.params.submissionId, auth.sessionGeneration, auth.user?.id] as const,
  ([id, submissionId]) => {
    if (typeof id === 'string' && id && typeof submissionId === 'string' && submissionId) {
      void load(id, submissionId)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  clearTimeout(copyTimer)
  disposed = true
  loadRequest?.abort()
  loadGeneration += 1
  disposePoll()
})
</script>

<template>
  <section v-loading="loading" class="contest-submission">
    <div class="back-links">
      <el-button size="small" @click="$router.push(`/contests/${route.params.id}`)">
        返回比赛
      </el-button>
      <el-button size="small" @click="$router.push(`/contests/${route.params.id}/submissions`)">
        比赛提交列表
      </el-button>
    </div>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    >
      <router-link
        v-if="errorMessage.includes('登录')"
        :to="{ name: 'login', query: { next: route.fullPath } }"
      >
        <el-button size="small">登录</el-button>
      </router-link>
    </el-alert>

    <template v-else-if="view">
      <header class="head oj-stagger" :data-verdict="view.verdict" style="--stagger: 0">
        <div>
          <h2>提交 #{{ view.id }}</h2>
          <p class="meta">
            <span>比赛：</span>
            <router-link :to="`/contests/${route.params.id}`">#{{ route.params.id }}</router-link>
            <span v-if="view.contest_label" class="divider">·</span>
            <span v-if="view.contest_label">题 {{ view.contest_label }}.</span>
            <router-link :to="problemLink(view)">{{ view.problem.title }}</router-link>
            <span class="divider">·</span>
            <span>用户：</span>
            <router-link :to="`/users/${view.user.username}`">{{ view.user.nickname }}</router-link>
            <span class="divider">·</span>
            <span>{{ formatTime(view.submitted_at) }}</span>
          </p>
        </div>
        <div class="badges">
          <el-tag :type="verdictType(view.verdict)" size="large">
            {{ view.verdict ? VERDICT_LABELS[view.verdict] ?? view.verdict : '待评测' }}
          </el-tag>
          <el-tag type="info">{{ STATE_LABELS[view.state] ?? view.state }}</el-tag>
          <el-tag v-if="!view.is_official" type="warning" effect="plain">测试提交</el-tag>
          <el-tag v-if="polling" type="warning" effect="plain">轮询中</el-tag>
        </div>
      </header>

      <el-alert
        v-if="pollError"
        type="warning"
        :closable="false"
        :title="pollError"
        class="state"
      />
      <el-button v-if="pollError && !polling" size="small" @click="startPoll()">重试读取评测结果</el-button>

      <el-alert
        v-if="detail?.rejudging"
        type="info"
        :closable="false"
        class="state"
        title="重判进行中"
      >
        暂时显示上次结果（{{ effective ? formatTime(effective.finished_at) : '—' }}），
        新结果生效后会更新。
      </el-alert>

      <el-descriptions v-if="detail" :column="3" border class="summary oj-stagger" style="--stagger: 1">
        <el-descriptions-item label="评测轮次">
          第 {{ current?.generation }} 轮 · 已尝试 {{ current?.attempt_count }} 次
        </el-descriptions-item>
        <el-descriptions-item label="用时 / 内存">
          {{ current ? resource(current) : '—' }}
        </el-descriptions-item>
        <el-descriptions-item label="计入成绩的结果">
          {{ effective ? `${effective.verdict ?? '—'} · ${formatTime(effective.finished_at)}` : '—' }}
        </el-descriptions-item>
      </el-descriptions>

      <template v-if="detail">
        <h3>测试点</h3>
        <el-table :data="detail.case_results" size="small" class="oj-table oj-stagger" style="--stagger: 2" empty-text="等待评测结果">
          <el-table-column prop="ordinal" label="#" width="60" />
          <el-table-column prop="case_id" label="测试点" width="110" />
          <el-table-column label="结果" width="100">
            <template #default="{ row }">
              <el-tag :type="verdictType(row.verdict)" size="small">
                {{ row.verdict ? VERDICT_LABELS[row.verdict] ?? row.verdict : '—' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="CPU / 内存">
            <template #default="{ row }">
              <span class="mono-cell">{{ resource(row) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="退出 / 信号">
            <template #default="{ row }">
              <span class="mono-cell">{{ row.exit_code ?? '—' }} / {{ row.signal ?? '—' }}</span>
            </template>
          </el-table-column>
        </el-table>

        <template v-if="detail.compile_log">
          <h3>
            编译日志
            <el-tag v-if="detail.compile_log_truncated" size="small" type="warning">已截断</el-tag>
          </h3>
          <pre class="log">{{ detail.compile_log }}</pre>
        </template>

        <template v-if="source">
          <div class="source-head">
            <h3>源码</h3>
            <el-button size="small" @click="copySource">
              <OjIcon :name="copiedSource ? 'check' : 'copy'" :size="13" />
              <span>{{ copiedSource ? '已复制' : '复制源码' }}</span>
            </el-button>
          </div>
          <pre class="log source">{{ source }}</pre>
        </template>
      </template>

      <el-alert
        v-else
        type="info"
        :closable="false"
        class="state"
        title="仅本人或管理员可查看逐点结果、源码与编译日志"
      />
    </template>
  </section>
</template>

<style scoped>
.contest-submission {
  min-height: 240px;
}

.back-links {
  display: flex;
  gap: 8px;
  margin-bottom: 14px;
}

.head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  align-items: flex-start;
  padding: 18px 22px;
  border: 1px solid var(--line);
  border-inline-start: 4px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
}

.head[data-verdict='AC'] {
  border-inline-start-color: var(--easy);
}

.head[data-verdict='TLE'],
.head[data-verdict='MLE'] {
  border-inline-start-color: var(--medium);
}

.head[data-verdict]:not([data-verdict='AC']):not([data-verdict='TLE']):not([data-verdict='MLE']) {
  border-inline-start-color: var(--hard);
}

.head h2 {
  margin: 0 0 8px;
  font-size: 1.35rem;
}

.meta {
  margin: 0;
  font-size: 0.85rem;
  color: var(--muted);
}

.meta a {
  color: var(--accent);
  font-weight: 600;
  text-decoration: none;
}

.meta a:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}

.divider {
  margin: 0 6px;
}

.badges {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.state {
  margin: 14px 0;
}

.summary {
  margin: 16px 0;
}

h3 {
  margin: 22px 0 10px;
  font-size: 1rem;
  font-weight: 750;
}

.source-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 22px;
  margin-bottom: 10px;
}

.source-head h3 {
  margin: 0;
}

.source-head :deep(.el-button > span) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.mono-cell {
  font-family: var(--mono);
  font-variant-numeric: tabular-nums;
}

.log {
  background: var(--subtle);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 14px;
  overflow: auto;
  max-height: 360px;
  font-family: var(--mono);
  font-size: 13px;
  white-space: pre-wrap;
  word-break: break-word;
}

.source {
  max-height: 480px;
}
</style>
