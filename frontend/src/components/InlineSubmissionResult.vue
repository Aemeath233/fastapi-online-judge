<script setup lang="ts">
/** 题目页内联评测结果（本机试用 R2）：只展示当前提交，不请求源码。 */

import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { getContestSubmission } from '@/api/contests'
import { ApiError } from '@/api/http'
import {
  STATE_LABELS,
  VERDICT_LABELS,
  getSubmission,
  verdictType,
  type RunState,
  type SubmissionDetail,
  type SubmissionSummary,
  type Verdict,
} from '@/api/submissions'
import { useRunPolling } from '@/composables/runPolling'
import { useAuthStore } from '@/stores/auth'

type View = SubmissionDetail | SubmissionSummary

const props = defineProps<{
  submissionId: string
  context: 'practice' | 'contest'
  contestId?: string
  initialState: RunState
  initialVerdict?: Verdict | null
  /** 发起时的账号 */
  ownerId: string | null
}>()
const emit = defineEmits<{ accepted: [] }>()

const store = useAuthStore()
const ownerSession = store.sessionGeneration
const detail = ref<SubmissionDetail | null>(null)
const summary = ref<SubmissionSummary | null>(null)
const errorMessage = ref('')
const loading = ref(true)
let disposed = false

class StaleResultError extends Error {}

const contestId = computed(() => String(props.contestId ?? ''))

function isDetail(value: View): value is SubmissionDetail {
  return 'current_run' in value
}

function isTerminal(value: View): boolean {
  return isDetail(value) ? value.current_run.state === 'FINISHED' : value.state === 'FINISHED'
}

function ownsResult(): boolean {
  return (
    !disposed &&
    store.sessionGeneration === ownerSession &&
    (store.user?.id ?? null) === props.ownerId
  )
}

async function fetchResult(signal: AbortSignal): Promise<View> {
  if (!ownsResult()) throw new StaleResultError()
  const value =
    props.context === 'contest'
      ? await getContestSubmission(contestId.value, props.submissionId, {
          notifyUnauthorized: false,
          signal,
        })
      : await getSubmission(props.submissionId, { notifyUnauthorized: false, signal })
  if (!ownsResult() || String(value.id) !== props.submissionId) throw new StaleResultError()
  if (isDetail(value)) {
    const actualContest = value.contest_id === null ? '' : String(value.contest_id)
    if (props.context === 'contest' ? actualContest !== contestId.value : actualContest !== '') {
      throw new StaleResultError()
    }
  }
  return value
}

const { start, stop, dispose, polling } = useRunPolling<View>({
  fetcher: fetchResult,
  isTerminal,
  onData: (value) => {
    if (!ownsResult() || String(value.id) !== props.submissionId) return
    errorMessage.value = ''
    loading.value = false
    if (isDetail(value)) {
      detail.value = value
      summary.value = null
    } else {
      summary.value = value
      detail.value = null
    }
    const verdict = isDetail(value) ? value.effective_run?.verdict : value.verdict
    if (isTerminal(value) && verdict === 'AC') emit('accepted')
  },
  onError: (error) => {
    if (disposed) return
    if (error instanceof StaleResultError || !ownsResult()) {
      stop()
      return
    }
    loading.value = false
    if (
      error instanceof ApiError &&
      (error.status === 403 || error.status === 404)
    ) {
      // 无权限或资源不存在是终态：保留可展示文案并停止自动刷新
      stop()
      errorMessage.value = error.message
      return
    }
    if (
      error instanceof ApiError &&
      (error.code === 'AUTH_REQUIRED' || error.code === 'SESSION_EXPIRED')
    ) {
      stop()
      // 先确认这次请求仍属于当前账号/页面，再交给统一会话失效逻辑
      if (ownsResult()) store.expireSession()
      return
    }
    errorMessage.value = error instanceof ApiError ? error.message : '评测状态读取失败，稍后重试'
  },
})

const current = computed(() => detail.value?.current_run ?? null)
const effective = computed(() => detail.value?.effective_run ?? null)
const state = computed<RunState>(
  () => current.value?.state ?? summary.value?.state ?? props.initialState,
)
const verdict = computed<Verdict | null>(
  () => current.value?.verdict ?? summary.value?.verdict ?? props.initialVerdict ?? null,
)
const finished = computed(() => state.value === 'FINISHED')

const statusLabel = computed(() => {
  if (!finished.value) return STATE_LABELS[state.value] ?? state.value
  return verdict.value ? VERDICT_LABELS[verdict.value] ?? verdict.value : '已结束'
})
const statusType = computed(() =>
  verdict.value ? verdictType(verdict.value) : finished.value ? 'info' : 'warning',
)

const caseResults = computed(() => detail.value?.case_results ?? [])
const acceptedCases = computed(
  () => caseResults.value.filter((item) => item.verdict === 'AC').length,
)
const passedText = computed(() => {
  if (!finished.value) {
    return acceptedCases.value > 0 ? `已通过 ${acceptedCases.value} 个测试点` : ''
  }
  if (caseResults.value.length === 0) return ''
  return `通过 ${acceptedCases.value}/${caseResults.value.length}`
})

const cpuMs = computed(() => current.value?.max_cpu_ms ?? summary.value?.cpu_ms ?? null)
const memoryBytes = computed(
  () => current.value?.max_memory_bytes ?? summary.value?.memory_bytes ?? null,
)
const resourceText = computed(() => {
  const parts: string[] = []
  if (cpuMs.value !== null) parts.push(`CPU ${cpuMs.value} ms`)
  if (memoryBytes.value !== null) parts.push(`内存 ${(memoryBytes.value / 1024 / 1024).toFixed(1)} MiB`)
  return parts.join(' · ')
})

const detailLink = computed(() =>
  props.context === 'contest'
    ? `/contests/${encodeURIComponent(contestId.value)}/submissions/${encodeURIComponent(props.submissionId)}`
    : `/submissions/${encodeURIComponent(props.submissionId)}`,
)

const showEffectiveHint = computed(() => Boolean(detail.value?.rejudging && effective.value))
const effectiveLabel = computed(() =>
  effective.value?.verdict ? VERDICT_LABELS[effective.value.verdict] ?? effective.value.verdict : '—',
)
const effectiveTime = computed(() => {
  const value = effective.value?.finished_at
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
})

function retry(): void {
  if (!ownsResult() || polling.value) return
  errorMessage.value = ''
  loading.value = true
  start()
}

onMounted(start)
watch(ownsResult, (owned) => {
  if (!owned) stop()
})
onBeforeUnmount(() => {
  disposed = true
  dispose()
})
</script>

<template>
  <section v-if="ownsResult()" class="inline-result" aria-live="polite">
    <div class="result-head">
      <span class="result-title">本次提交 #{{ submissionId }}</span>
      <el-tag :type="statusType" size="small">{{ statusLabel }}</el-tag>
      <el-tag v-if="current && current.generation > 1" size="small" type="info" effect="plain">
        第 {{ current.generation }} 轮评测
      </el-tag>
    </div>

    <p v-if="showEffectiveHint" class="effective">
      上次结果：{{ effectiveLabel }}（{{ effectiveTime }}）
    </p>

    <p v-if="resourceText || passedText || loading" class="metrics">
      <span v-if="resourceText">{{ resourceText }}</span>
      <span v-if="passedText">{{ passedText }}</span>
      <span v-if="loading">正在读取评测详情…</span>
    </p>

    <p v-if="errorMessage" class="result-error">
      {{ errorMessage }}
      <el-button link type="primary" @click="retry">重试读取</el-button>
    </p>

    <router-link :to="detailLink" class="detail-link">查看详情</router-link>
  </section>
</template>

<style scoped>
.inline-result {
  padding: 16px;
}

.result-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.result-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
}

.effective,
.metrics,
.result-error {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--muted);
}

.metrics span + span::before {
  content: ' · ';
}

.result-error {
  color: var(--danger);
}

.detail-link {
  display: inline-block;
  margin-top: 8px;
  font-size: 0.875rem;
  text-underline-offset: 3px;
}
</style>
