<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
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
import { LANGUAGE_LABELS } from '@/api/problems'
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
  return !disposed && generation === loadGeneration && String(route.params.id) === id
}

async function loadProblems(detail: ContestDetail, generation: number): Promise<void> {
  problemItems.value = []
  problemError.value = ''
  if (detail.phase === 'upcoming') return
  try {
    const data = await listContestProblems(detail.id)
    if (!isCurrent(detail.id, generation)) return
    problemItems.value = data.items
  } catch (error) {
    if (!isCurrent(detail.id, generation)) return
    problemError.value = error instanceof ApiError ? error.message : '网络错误，题目加载失败'
  }
}

async function load(id: string): Promise<void> {
  const generation = ++loadGeneration
  loading.value = true
  actionLoading.value = false
  errorMessage.value = ''
  actionError.value = ''
  contest.value = null
  problemItems.value = []
  problemError.value = ''
  try {
    const detail = await getContest(id)
    if (!isCurrent(id, generation)) return
    contest.value = detail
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
  // 捕获发起时的路由/页面代次与身份，迟到响应不得改写当前页面。
  const id = contest.value.id
  const generation = loadGeneration
  const authenticated = store.isAuthenticated
  actionLoading.value = true
  actionError.value = ''
  try {
    const detail = await store.write((csrf) => registerContest(id, csrf))
    if (!isCurrent(id, generation) || store.isAuthenticated !== authenticated) return
    contest.value = detail
    // 报名成功后在当前页面重取题目，清除此前的未报名提示；无需刷新。
    await loadProblems(detail, generation)
  } catch (error) {
    if (!isCurrent(id, generation) || store.isAuthenticated !== authenticated) return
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
  const authenticated = store.isAuthenticated
  actionLoading.value = true
  actionError.value = ''
  try {
    await store.write((csrf) => unregisterContest(id, csrf))
    if (!isCurrent(id, generation) || store.isAuthenticated !== authenticated) return
    const detail = await getContest(id)
    if (isCurrent(id, generation)) contest.value = detail
  } catch (error) {
    if (!isCurrent(id, generation) || store.isAuthenticated !== authenticated) return
    actionError.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (isCurrent(id, generation)) actionLoading.value = false
  }
}

watch(
  () => route.params.id,
  (id) => {
    if (typeof id === 'string' && id) void load(id)
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  disposed = true
  loadGeneration += 1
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
      <header class="head">
        <div>
          <h2>{{ contest.title }}</h2>
          <p class="meta">
            <el-tag size="small">{{ CONTEST_PHASE_LABELS[contest.phase as ContestPhase] }}</el-tag>
            <span class="divider">·</span>
            服务器时间：{{ formatTime(contest.server_time) }}
          </p>
        </div>
        <div class="actions">
          <el-tag size="small" :type="isRegistered ? 'success' : 'info'" effect="plain">
            {{ registrationLabel(registration) }}
          </el-tag>
          <template v-if="!store.isAdmin">
            <el-button v-if="!store.isAuthenticated" type="primary" @click="toLogin">
              登录后报名
            </el-button>
            <el-button
              v-else-if="isRegistered"
              :loading="actionLoading"
              :disabled="!canUnregister || actionLoading"
              @click="onUnregister"
            >
              取消报名
            </el-button>
            <el-button
              v-else
              type="primary"
              :loading="actionLoading"
              :disabled="!registrationWindowOpen"
              @click="onRegister"
            >
              报名
            </el-button>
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

      <el-descriptions :column="2" border class="summary">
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
        <el-descriptions-item label="支持语言">
          <el-tag
            v-for="lang in contest.allowed_languages"
            :key="lang"
            size="small"
            effect="plain"
            class="lang-tag"
          >
            {{ LANGUAGE_LABELS[lang] ?? lang }}
          </el-tag>
        </el-descriptions-item>
      </el-descriptions>

      <div class="links">
        <el-button :disabled="isUpcoming" @click="router.push(`/contests/${contest.id}/standings`)">
          比赛榜单
        </el-button>
        <el-button :disabled="isUpcoming" @click="router.push(`/contests/${contest.id}/submissions`)">
          我的提交
        </el-button>
        <span v-if="isUpcoming" class="hint">榜单与提交在比赛开始后开放。</span>
      </div>

      <section v-if="contest.description_md" class="block">
        <h3>比赛说明</h3>
        <div class="markdown" v-html="descriptionHtml" />
      </section>

      <section class="block">
        <h3>比赛题目</h3>
        <p v-if="isUpcoming" class="count">
          赛前仅显示题目数量：共 {{ contest.problem_count }} 题，开始后显示题目标题。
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
            >
              重试加载题目
            </el-button>
            <router-link
              v-else
              :to="{ name: 'login', query: { next: route.fullPath } }"
            >
              <el-button size="small">登录</el-button>
            </router-link>
          </el-alert>
          <el-table v-else :data="problemItems" size="small" empty-text="暂无题目">
            <el-table-column prop="label" label="标号" width="90">
              <template #default="{ row }">
                <router-link :to="`/contests/${contest.id}/problems/${row.label}`">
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
  padding-top: 8px;
}

.head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}

.head h2 {
  margin: 0 0 8px;
}

.meta {
  margin: 0;
  font-size: 13px;
  color: #4e5969;
}

.divider {
  margin: 0 6px;
}

.actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.state {
  margin: 12px 0;
}

.hint {
  margin: 8px 0;
  font-size: 13px;
  color: #86909c;
}

.summary {
  margin-top: 16px;
}

.lang-tag {
  margin-right: 4px;
}

.links {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
  flex-wrap: wrap;
}

.block {
  margin-top: 24px;
  background: #fff;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  padding: 16px 20px;
}

.block h3 {
  margin: 0 0 12px;
  font-size: 16px;
}

.count {
  margin: 0;
  color: #4e5969;
  font-size: 14px;
}

.markdown :deep(p) {
  line-height: 1.8;
  margin: 8px 0;
}

.table :deep(a),
.markdown :deep(a) {
  color: #165dff;
  text-decoration: none;
}
</style>
