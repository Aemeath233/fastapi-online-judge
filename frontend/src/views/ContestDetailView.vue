<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  CONTEST_PHASE_LABELS,
  formatPenaltySeconds,
  getContest,
  listContestProblems,
  registerContest,
  registrationLabel,
  unregisterContest,
  type ContestDetail,
  type ContestPhase,
  type ContestProblemItem,
} from '@/api/contests'
import { ApiError } from '@/api/http'
import { renderMarkdown } from '@/api/markdown'
import OjIcon from '@/components/OjIcon.vue'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const store = useAuthStore()

const loading = ref(false)
const errorMessage = ref('')
const actionError = ref('')
const actionLoading = ref(false)
const contest = ref<ContestDetail | null>(null)
const problemItems = ref<ContestProblemItem[]>([])
const problemError = ref('')
let loadGeneration = 0
let disposed = false
let loadRequest: AbortController | null = null
let problemRequest: AbortController | null = null
let boundaryTimer: ReturnType<typeof setTimeout> | undefined
let loadedSession: number | undefined
let loadedUser: string | undefined

const descriptionHtml = computed(() => renderMarkdown(contest.value?.description_md))

const registration = computed(() => contest.value?.registration ?? null)
const isRegistered = computed(() => registration.value?.registered === true)

function nowMs(): number {
  return contest.value ? new Date(contest.value.server_time).getTime() : 0
}

const registrationWindowOpen = computed(() => {
  if (!contest.value) return false
  const now = nowMs()
  return (
    now >= new Date(contest.value.registration_open_at).getTime() &&
    now < new Date(contest.value.registration_close_at).getTime()
  )
})

const canUnregister = computed(() => {
  if (!contest.value) return false
  return nowMs() < new Date(contest.value.start_at).getTime()
})

const isUpcoming = computed(() => contest.value?.phase === 'upcoming')

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function isCurrent(id: string, generation: number): boolean {
  return !disposed && generation === loadGeneration && String(route.params.id) === id &&
    loadedSession === store.sessionGeneration && loadedUser === store.user?.id
}

function scheduleBoundary(detail: ContestDetail): void {
  clearTimeout(boundaryTimer)
  const now = Date.parse(detail.server_time)
  const future = [detail.registration_open_at, detail.registration_close_at, detail.start_at, detail.end_at]
    .map((value) => Date.parse(value)).filter((time) => time > now)
  if (!future.length) return
  const refresh = () => {
    if (disposed || document.hidden) return
    if (actionLoading.value) boundaryTimer = setTimeout(refresh, 250)
    else void load(detail.id)
  }
  boundaryTimer = setTimeout(refresh, Math.min(2147483647, Math.min(...future) - now + 100))
}

function showDetail(detail: ContestDetail): void {
  contest.value = detail
  scheduleBoundary(detail)
}

async function loadProblems(detail: ContestDetail, generation: number): Promise<void> {
  problemRequest?.abort()
  problemItems.value = []
  problemError.value = ''
  if (detail.phase === 'upcoming') return
  const request = new AbortController()
  problemRequest = request
  const current = () => !request.signal.aborted && isCurrent(detail.id, generation)
  try {
    const data = await listContestProblems(detail.id, {
      signal: request.signal,
      notifyUnauthorized: current,
    })
    if (!current()) return
    problemItems.value = data.items
  } catch (error) {
    if (!current()) return
    problemError.value = error instanceof ApiError ? error.message : '网络错误，题目加载失败'
  } finally {
    if (problemRequest === request) problemRequest = null
  }
}

async function load(id: string): Promise<void> {
  const generation = ++loadGeneration
  loadedSession = store.sessionGeneration
  loadedUser = store.user?.id
  loadRequest?.abort()
  problemRequest?.abort()
  loadRequest = new AbortController()
  clearTimeout(boundaryTimer)
  loading.value = true
  actionLoading.value = false
  errorMessage.value = ''
  actionError.value = ''
  contest.value = null
  problemItems.value = []
  problemError.value = ''
  try {
    const detail = await getContest(id, {
      signal: loadRequest.signal,
      notifyUnauthorized: () => isCurrent(id, generation),
    })
    if (!isCurrent(id, generation)) return
    showDetail(detail)
    loading.value = false
    await loadProblems(detail, generation)
  } catch (error) {
    if (!isCurrent(id, generation)) return
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (isCurrent(id, generation)) loading.value = false
  }
}

async function toLogin(): Promise<void> {
  await router.push({ name: 'login', query: { next: route.fullPath } })
}

async function onRegister(): Promise<void> {
  if (!contest.value || actionLoading.value) return
  if (!store.isAuthenticated) {
    await toLogin()
    return
  }
  const id = contest.value.id
  const generation = loadGeneration
  const current = () => isCurrent(id, generation)
  actionLoading.value = true
  actionError.value = ''
  try {
    const detail = await store.write((csrf) => current()
      ? registerContest(id, csrf, { notifyUnauthorized: current })
      : Promise.resolve(null))
    if (!current() || !detail) return
    showDetail(detail)
    await loadProblems(detail, generation)
  } catch (error) {
    if (!current()) return
    actionError.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (isCurrent(id, generation)) actionLoading.value = false
  }
}

async function retryProblems(): Promise<void> {
  if (!contest.value || disposed) return
  await loadProblems(contest.value, loadGeneration)
}

async function onUnregister(): Promise<void> {
  if (!contest.value || actionLoading.value) return
  const id = contest.value.id
  const generation = loadGeneration
  const current = () => isCurrent(id, generation)
  actionLoading.value = true
  actionError.value = ''
  try {
    await store.write((csrf) => current()
      ? unregisterContest(id, csrf, { notifyUnauthorized: current })
      : Promise.resolve())
    if (!current()) return
    const detail = await getContest(id, { signal: loadRequest?.signal, notifyUnauthorized: current })
    if (current()) {
      showDetail(detail)
      await loadProblems(detail, generation)
    }
  } catch (error) {
    if (!current()) return
    actionError.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (isCurrent(id, generation)) actionLoading.value = false
  }
}

watch(
  [() => route.params.id, () => store.user?.id, () => store.sessionGeneration],
  ([id]) => {
    if (typeof id === 'string' && id) void load(id)
  },
  { immediate: true },
)

function onVisibility(): void {
  const id = route.params.id
  if (!document.hidden && typeof id === 'string' && !actionLoading.value) void load(id)
}

onMounted(() => document.addEventListener('visibilitychange', onVisibility))
onBeforeUnmount(() => {
  disposed = true
  loadGeneration += 1
  loadRequest?.abort()
  problemRequest?.abort()
  clearTimeout(boundaryTimer)
  document.removeEventListener('visibilitychange', onVisibility)
})
</script>

<template>
  <section v-loading="loading" class="contest-detail">
    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    >
      <el-button size="small" @click="load(String(route.params.id))">重试</el-button>
    </el-alert>

    <template v-else-if="contest">
      <header class="head oj-stagger" style="--stagger: 0">
        <div class="head-info">
          <div class="head-badges">
            <span class="phase-pill" :class="contest.phase">
              <span v-if="contest.phase === 'running'" class="live-dot" aria-hidden="true" />
              <span>{{ CONTEST_PHASE_LABELS[contest.phase as ContestPhase] }}</span>
            </span>
            <el-tag size="small" :type="isRegistered ? 'success' : 'info'" effect="plain">
              {{ registrationLabel(registration) }}
            </el-tag>
          </div>
          <h1 class="page-title">{{ contest.title }}</h1>
        </div>
        <div class="actions">
          <template v-if="!store.isAdmin">
            <el-button v-if="!store.isAuthenticated" type="primary" @click="toLogin">登录后报名</el-button>
            <el-button
              v-else-if="isRegistered"
              :loading="actionLoading"
              :disabled="!canUnregister || actionLoading"
              @click="onUnregister"
            >取消报名</el-button>
            <el-button
              v-else
              type="primary"
              :loading="actionLoading"
              :disabled="actionLoading || !registrationWindowOpen"
              @click="onRegister"
            >报名</el-button>
          </template>
          <el-tag v-else size="small" type="info">管理员无需报名</el-tag>
        </div>
      </header>

      <el-alert
        v-if="actionError"
        type="error"
        :closable="false"
        :title="actionError"
        class="state"
      />

      <p v-if="!store.isAdmin && store.isAuthenticated && isRegistered && !canUnregister" class="hint">
        比赛开始后不可取消报名。
      </p>
      <p
        v-else-if="!store.isAdmin && store.isAuthenticated && !isRegistered && !registrationWindowOpen"
        class="hint"
      >
        当前不在报名窗口内（{{ formatTime(contest.registration_open_at) }} 至
        {{ formatTime(contest.registration_close_at) }}）。
      </p>

      <el-descriptions :column="2" border class="summary oj-stagger" style="--stagger: 1">
        <el-descriptions-item label="开始时间">{{ formatTime(contest.start_at) }}</el-descriptions-item>
        <el-descriptions-item label="结束时间">{{ formatTime(contest.end_at) }}</el-descriptions-item>
        <el-descriptions-item label="报名窗口">
          {{ formatTime(contest.registration_open_at) }} 至
          {{ formatTime(contest.registration_close_at) }}
        </el-descriptions-item>
        <el-descriptions-item label="罚时">
          每题 {{ formatPenaltySeconds(contest.penalty_seconds) }}
        </el-descriptions-item>
        <el-descriptions-item label="题目数量">{{ contest.problem_count }} 题</el-descriptions-item>
      </el-descriptions>

      <div class="links oj-stagger" style="--stagger: 2">
        <el-button :disabled="isUpcoming" @click="router.push(`/contests/${contest.id}/standings`)">
          <OjIcon name="chart" :size="14" />比赛榜单
        </el-button>
        <el-button :disabled="isUpcoming" @click="router.push(`/contests/${contest.id}/submissions`)">
          <OjIcon name="history" :size="14" />我的提交
        </el-button>
        <span v-if="isUpcoming" class="hint">榜单与提交在比赛开始后开放。</span>
      </div>

      <section v-if="contest.description_md" class="block oj-stagger" style="--stagger: 3">
        <h3>比赛说明</h3>
        <div class="markdown" v-html="descriptionHtml" />
      </section>

      <section class="block oj-stagger" style="--stagger: 4">
        <h3>比赛题目</h3>
        <p v-if="isUpcoming" class="count">
          共 {{ contest.problem_count }} 题，开赛后可查看。
        </p>
        <template v-else>
          <el-alert
            v-if="problemError"
            type="error"
            :closable="false"
            :title="problemError"
            class="state"
          >
            <el-button
              v-if="store.isAuthenticated"
              size="small"
              :disabled="actionLoading"
              @click="retryProblems"
            >重试加载题目</el-button>
            <router-link
              v-else
              :to="{ name: 'login', query: { next: route.fullPath } }"
            >
              <el-button size="small">登录</el-button>
            </router-link>
          </el-alert>
          <el-table v-else :data="problemItems" size="small" class="oj-table" empty-text="暂无题目">
            <el-table-column prop="label" label="标号" width="90">
              <template #default="{ row }">
                <router-link :to="`/contests/${contest.id}/problems/${row.label}`" class="label-pill">
                  {{ row.label }}
                </router-link>
              </template>
            </el-table-column>
            <el-table-column prop="title" label="标题">
              <template #default="{ row }">
                <router-link :to="`/contests/${contest.id}/problems/${row.label}`">
                  {{ row.title }}
                </router-link>
              </template>
            </el-table-column>
          </el-table>
        </template>
      </section>
    </template>
  </section>
</template>

<style scoped>
.contest-detail {
  min-height: 240px;
}

.head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  padding: clamp(18px, 3vw, 26px);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
}

.head-info {
  min-width: 0;
  flex: 1;
}

.head-badges {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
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

.actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.state {
  margin: 14px 0;
}

.hint {
  margin: 10px 0;
  font-size: 0.85rem;
  color: var(--muted);
}

.summary {
  margin-top: 18px;
}

.links {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 16px;
  flex-wrap: wrap;
}

.links :deep(.el-button + .el-button) {
  margin-left: 0;
}

.links :deep(.el-button > span) {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.block {
  margin-top: 20px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 18px 22px;
  box-shadow: var(--shadow-sm);
}

.block h3 {
  margin: 0 0 12px;
  font-size: 1rem;
  font-weight: 750;
}

.count {
  margin: 0;
  color: var(--muted);
  font-size: 0.9rem;
}

.label-pill {
  display: inline-grid;
  place-items: center;
  min-width: 28px;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-family: var(--mono);
  font-weight: 700;
}

.markdown :deep(p) {
  line-height: 1.8;
  margin: 8px 0;
}

.markdown :deep(a) {
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 3px;
}
</style>
