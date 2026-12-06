<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  createContestSubmission,
  getContest,
  getContestProblem,
  type ContestDetail,
  type ContestProblemDetail,
  type SubmissionAccepted,
} from '@/api/contests'
import { ApiError } from '@/api/http'
import { problemStatementSource } from '@/api/markdown'
import { getLanguages, type Language } from '@/api/users'
import CodeEditor from '@/components/CodeEditor.vue'
import InlineSubmissionResult from '@/components/InlineSubmissionResult.vue'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import OjIcon from '@/components/OjIcon.vue'
import ProblemStatement from '@/components/ProblemStatement.vue'
import { contestAttachmentPath } from '@/api/attachments'
import ProblemWorkspace from '@/components/ProblemWorkspace.vue'
import {
  claimAnonymousDraft,
  loadPreferredLanguage,
  savePreferredLanguage,
  stageAnonymousDraft,
  useProblemDraft,
  type DraftKey,
} from '@/composables/drafts'
import { IdempotentSubmitter, submitWithRetry } from '@/composables/submission'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const store = useAuthStore()

const loading = ref(false)
const errorMessage = ref('')
const notFound = ref(false)
const contest = ref<ContestDetail | null>(null)
const problem = ref<ContestProblemDetail | null>(null)
const languages = ref<Language[]>([])
const languageError = ref(false)
const language = ref('')
const source = ref('')
const submitting = ref(false)
const submitError = ref('')
const activeSubmission = ref<SubmissionAccepted | null>(null)

class StaleSubmissionError extends Error {}

const submitter = new IdempotentSubmitter()
let submitEpoch = 0
let disposed = false
let loadGeneration = 0
let loadRequest: AbortController | undefined

const contestId = computed(() => String(route.params.id ?? ''))
const label = computed(() => String(route.params.label ?? ''))
// 优先使用已加载题面绑定的比赛 ID：路由切换后、新题面返回前，
// 旧草稿仍按旧比赛上下文保存，避免写进新比赛的草稿键
const draftContext = computed(() => `contest:${problem.value?.contest_id ?? contestId.value}`)

const statement = computed(() => problem.value ? problemStatementSource(problem.value) : '')

const availableLanguages = computed(() => languages.value
  .filter((item) => item.enabled)
  .map((item) => ({
    key: item.language_key,
    label: item.display_name,
    environment: item.environment_version,
  })))

const draftKey = computed<DraftKey>(() => ({
  userId: store.user?.id ?? null,
  problemId: problem.value?.id ?? '',
  language: language.value,
  context: draftContext.value,
}))

function limitRows(p: ContestProblemDetail) {
  return [
    { label: 'CPU 时间', value: `${p.limits.cpu_ms} ms` },
    { label: '总耗时', value: `${p.limits.wall_ms} ms` },
    { label: '内存', value: `${Math.round(p.limits.memory_bytes / 1024 / 1024)} MiB` },
    { label: '输出上限', value: `${Math.round(p.limits.output_bytes / 1024)} KiB` },
  ]
}

const {
  draftError, conflict, resolveConflict, undoSource, recoverable, flushDraft, loadSource, undoRestore, restoreCandidate,
} = useProblemDraft(source, () => problem.value && language.value ? draftKey.value : null)

function restoreDraft(followLoginLanguage = true): void {
  if (!problem.value) return
  const staged = store.user
    ? claimAnonymousDraft(store.user.id, problem.value.id, draftKey.value.context)
    : undefined
  if (staged && (followLoginLanguage || staged.language === language.value) &&
    availableLanguages.value.some((item) => item.key === staged.language)) {
    language.value = staged.language
    loadSource(problem.value.slug, staged.source, `contest:${problem.value.contest_id}`)
  } else {
    loadSource(problem.value.slug, undefined, `contest:${problem.value.contest_id}`)
  }
}

function prepareAnonymousDraft(): void {
  if (!store.isAuthenticated && problem.value && language.value) {
    flushDraft()
    stageAnonymousDraft(draftKey.value, source.value)
  }
}

function onLanguageChange(value: string): void {
  // 切换语言前先按旧键保存当前源码，再加载新语言草稿
  flushDraft()
  savePreferredLanguage(store.user?.id ?? null, value)
  language.value = value
  restoreDraft(false)
}

async function load(id: string, problemLabel: string): Promise<void> {
  const generation = ++loadGeneration
  loadRequest?.abort()
  const request = new AbortController()
  loadRequest = request
  const session = store.sessionGeneration
  const userId = store.user?.id
  const current = () => !disposed && !request.signal.aborted && generation === loadGeneration &&
    session === store.sessionGeneration && userId === store.user?.id &&
    String(route.params.id) === id && String(route.params.label) === problemLabel
  submitEpoch += 1
  submitting.value = false
  submitError.value = ''
  activeSubmission.value = null
  submitter.reset()
  if (problem.value) flushDraft()
  loading.value = true
  errorMessage.value = ''
  notFound.value = false
  languageError.value = false
  contest.value = null
  problem.value = null
  source.value = ''
  try {
    const options = { signal: request.signal, notifyUnauthorized: current }
    const [contestDetail, problemDetail, languageList] = await Promise.all([
      getContest(id, options),
      getContestProblem(id, problemLabel, options),
      getLanguages().catch(() => null),
    ])
    if (!current()) return
    contest.value = contestDetail
    problem.value = problemDetail
    languageError.value = languageList === null
    languages.value = languageList?.items ?? []
    const allowed = availableLanguages.value.map((item) => item.key)
    const preferred = loadPreferredLanguage(store.user?.id ?? null)
    language.value = preferred && allowed.includes(preferred) ? preferred : allowed[0] ?? ''
    restoreDraft()
  } catch (error) {
    if (!current()) return
    if (error instanceof ApiError && error.code === 'NOT_FOUND') {
      notFound.value = true
    } else {
      errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
    }
  } finally {
    if (current()) loading.value = false
  }
}

async function onSubmit(): Promise<void> {
  if (!problem.value || submitting.value) return
  if (source.value.trim() === '') {
    submitError.value = '源码不能为空'
    return
  }
  if (!language.value) {
    submitError.value = '当前没有可用的语言'
    return
  }
  if (!store.isAuthenticated) {
    prepareAnonymousDraft()
    await router.push({ name: 'login', query: { next: route.fullPath } })
    return
  }
  const attempt = {
    epoch: ++submitEpoch,
    userId: store.user?.id ?? null,
    session: store.sessionGeneration,
    contestId: contestId.value,
    label: label.value,
    problemId: problem.value.id,
    language: language.value,
    source: source.value,
  }
  const payload = {
    problem_label: attempt.label,
    language_key: attempt.language,
    source_code: attempt.source,
  }
  const ownsAttempt = (): boolean =>
    !disposed &&
    attempt.epoch === submitEpoch &&
    store.sessionGeneration === attempt.session &&
    store.user?.id === attempt.userId &&
    contestId.value === attempt.contestId &&
    label.value === attempt.label &&
    problem.value?.id === attempt.problemId

  submitting.value = true
  submitError.value = ''
  try {
    flushDraft()
    const accepted = await store.write((csrf) => {
      if (!ownsAttempt()) throw new StaleSubmissionError()
      return submitWithRetry(submitter, payload, (body, key) => {
        // 切赛、切题、切号或离开页面后，禁止把旧操作发到旧目标
        if (!ownsAttempt()) throw new StaleSubmissionError()
        return createContestSubmission(attempt.contestId, body, key, csrf, {
          notifyUnauthorized: false,
        })
      })
    })
    if (!ownsAttempt()) return
    submitter.reset()
    activeSubmission.value = accepted
  } catch (error) {
    if (!ownsAttempt()) return
    if (
      error instanceof ApiError &&
      (error.code === 'AUTH_REQUIRED' || error.code === 'SESSION_EXPIRED')
    ) {
      store.expireSession()
      await router.push({ name: 'login', query: { next: route.fullPath } })
      return
    }
    submitError.value = error instanceof ApiError ? error.message : '网络错误，提交未受理'
  } finally {
    if (attempt.epoch === submitEpoch) submitting.value = false
  }
}

watch(
  [() => route.params.id, () => route.params.label, () => store.user?.id, () => store.sessionGeneration],
  ([id, problemLabel]) => {
    if (typeof id === 'string' && id && typeof problemLabel === 'string' && problemLabel) {
      void load(id, problemLabel)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  disposed = true
  loadRequest?.abort()
  loadGeneration += 1
  submitEpoch += 1
  activeSubmission.value = null
})
</script>

<template>
  <section v-loading="loading && Boolean(problem)" class="contest-problem">
    <LoadingSkeleton v-if="loading && !problem" label="正在加载比赛题面" :rows="5" />
    <el-result
      v-else-if="notFound"
      icon="warning"
      title="比赛题目不可用"
      sub-title="题目可能不存在，或比赛尚未开始/未报名。"
    >
      <template #extra>
        <el-button type="primary" @click="router.push(`/contests/${contestId}`)">
          返回比赛
        </el-button>
      </template>
    </el-result>

    <el-alert
      v-else-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    >
      <div class="alert-actions">
        <el-button size="small" @click="load(contestId, label)">重试</el-button>
        <router-link
          v-if="!store.isAuthenticated"
          :to="{ name: 'login', query: { next: route.fullPath } }"
        >
          <el-button size="small">登录</el-button>
        </router-link>
      </div>
    </el-alert>

    <ProblemWorkspace v-else-if="problem" :submission-id="activeSubmission?.submission_id">
      <template #heading>
        <header class="work-heading contest-heading">
          <router-link class="contest-crumb" :to="{ name: 'contest-detail', params: { id: contestId } }">
            <OjIcon name="trophy" :size="14" />
            <span>{{ contest?.title ?? '返回比赛' }}</span>
          </router-link>
          <h1 class="page-title">
            <span class="contest-label-pill">{{ label }}.</span> {{ problem.title }}
          </h1>
        </header>
      </template>

      <template #statement>
        <article class="statement">
          <header class="head">
            <p class="limits">
              <span v-for="row in limitRows(problem)" :key="row.label" class="limit-chip">
                <span class="limit-label">{{ row.label }}</span>
                <strong class="limit-value">{{ row.value }}</strong>
              </span>
            </p>
            <p class="languages">
              <span class="lang-heading">可用语言</span>
              <span v-for="lang in availableLanguages" :key="lang.key" class="lang-pill">
                {{ lang.label }}
              </span>
            </p>
          </header>

          <ProblemStatement :markdown="statement" :samples="problem.samples"
            :attachment-base="contestAttachmentPath(problem.contest_id, problem.label, problem.version.id)" />
        </article>
      </template>

      <template #editor>
        <div class="editor-head">
          <h2><OjIcon name="code" :size="16" />代码编辑器</h2>
          <el-select
            :model-value="language"
            size="small"
            class="lang-select"
            aria-label="编程语言"
            :disabled="availableLanguages.length <= 1"
            @update:model-value="onLanguageChange"
          >
            <el-option
              v-for="item in availableLanguages"
              :key="item.key"
              :label="item.label"
              :value="item.key"
            />
          </el-select>
        </div>
        <p v-if="availableLanguages.length > 1" class="env-hint">
          {{ availableLanguages.find((item) => item.key === language)?.environment }}
        </p>
        <el-alert v-if="languageError" type="error" :closable="false" title="语言列表读取失败">
          <el-button size="small" @click="load(contestId, label)">重试</el-button>
        </el-alert>
        <el-alert
          v-else-if="availableLanguages.length === 0"
          type="warning"
          :closable="false"
          title="当前比赛与题目没有共同允许的语言"
        />
        <CodeEditor v-if="language" v-model="source" :language="language" :height="392" @submit="onSubmit" />
        <div class="editor-footer">
          <p v-if="draftError" class="draft-hint" role="alert">{{ draftError }}</p>
          <div v-if="conflict" class="draft-recovery">
            <el-button size="small" @click="resolveConflict(true)">保留此页代码</el-button>
            <el-button size="small" @click="resolveConflict(false)">使用另一页的代码</el-button>
          </div>
          <div class="editor-actions">
            <router-link
              v-if="store.isAuthenticated"
              class="history-link"
              :to="{ name: 'contest-submissions', params: { id: contestId }, query: { problem_label: label } }"
            ><OjIcon name="history" :size="14" />本题提交记录</router-link>
            <el-button v-if="recoverable" size="small" text
              :disabled="submitting" @click="restoreCandidate">恢复{{ recoverable.label }}</el-button>
            <el-button v-if="undoSource !== null" size="small" text @click="undoRestore">撤销恢复</el-button>
            <el-button
              type="primary"
              class="oj-pressable"
              :loading="submitting"
              :disabled="submitting || availableLanguages.length === 0"
              @click="onSubmit"
            ><OjIcon v-if="!submitting" name="send" :size="14" />提交</el-button>
          </div>
          <p v-if="!store.isAuthenticated" class="login-hint">
            <router-link :to="{ name: 'login', query: { next: route.fullPath } }" @click="prepareAnonymousDraft">
              登录后提交
            </router-link>
          </p>
          <el-alert
            v-if="submitError"
            type="error"
            :closable="false"
            :title="submitError"
            class="submit-error"
          />
        </div>
      </template>

      <template #result>
        <InlineSubmissionResult
          v-if="activeSubmission"
          :key="`${activeSubmission.submission_id}-${contestId}-${label}-${store.user?.id ?? 'anon'}`"
          :submission-id="activeSubmission.submission_id"
          context="contest"
          :contest-id="contestId"
          :initial-state="activeSubmission.state"
          :initial-verdict="activeSubmission.verdict"
          :owner-id="store.user?.id ?? null"
        />
      </template>
    </ProblemWorkspace>
  </section>
</template>

<style scoped>
.contest-problem {
  min-height: 240px;
}

.alert-actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}

.contest-heading {
  display: grid;
  gap: 8px;
}

.contest-crumb {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  width: fit-content;
  padding: 4px 10px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--subtle);
  color: var(--ink-secondary);
  font-size: 12px;
  font-weight: 500;
  text-decoration: none;
  transition: border-color 0.16s var(--ease-out), color 0.16s var(--ease-out), background-color 0.16s var(--ease-out);
}

.contest-crumb:hover {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent-strong);
}

.contest-label-pill {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  margin-right: 4px;
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-family: var(--mono);
  font-size: 0.9em;
  font-weight: 700;
}

.limits {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0 0 10px;
}

.limit-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--subtle);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.limit-label {
  color: var(--muted);
}

.limit-value {
  color: var(--ink);
  font-weight: 600;
}

.languages {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0;
  font-size: 12px;
}

.lang-heading {
  color: var(--muted);
}

.lang-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink-secondary);
  font-size: 12px;
  font-weight: 500;
}

.editor-head h2 {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}

.history-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 13px;
  color: var(--muted);
  text-decoration: none;
  margin-right: auto;
  transition: color 0.16s var(--ease-out);
}

.history-link:hover {
  color: var(--accent-strong);
}

.editor-actions :deep(.el-button > span) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
</style>
