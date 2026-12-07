<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import {
  DIFFICULTY_LABELS,
  getProblem,
  type ProblemDetail,
} from '@/api/problems'
import { createSubmission, type SubmissionAccepted } from '@/api/submissions'
import { getLanguages, type Language } from '@/api/users'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import OjIcon from '@/components/OjIcon.vue'
import CodeEditor from '@/components/CodeEditor.vue'
import InlineSubmissionResult from '@/components/InlineSubmissionResult.vue'
import ProblemSolutions from '@/components/ProblemSolutions.vue'
import ProblemStudyActions from '@/components/ProblemStudyActions.vue'
import PracticeTrial from '@/components/PracticeTrial.vue'
import ProblemStatement from '@/components/ProblemStatement.vue'
import { practiceAttachmentPath } from '@/api/attachments'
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
const problem = ref<ProblemDetail | null>(null)
const languages = ref<Language[]>([])
const languageError = ref(false)
const language = ref('')
const source = ref('')
const submitting = ref(false)
const submitError = ref('')
const versionStale = ref(false)
const refreshingStatement = ref(false)
const refreshError = ref('')
const activeSubmission = ref<SubmissionAccepted | null>(null)
const solutionRefresh = ref(0)
const workspace = ref<InstanceType<typeof ProblemWorkspace> | null>(null)
const trial = ref<InstanceType<typeof PracticeTrial> | null>(null)
function runCode(): void {
  if (versionStale.value || !languageAllowed.value) return
  workspace.value?.showConsole('trial')
  void trial.value?.run()
}

class StaleSubmissionError extends Error {}

const submitter = new IdempotentSubmitter()
let submitEpoch = 0
let disposed = false
let loadGeneration = 0

const statement = computed(() => problem.value?.statement_md ?? '')

const availableLanguages = computed(() => languages.value
  .filter((item) => item.enabled)
  .map((item) => ({
    key: item.language_key,
    label: item.display_name,
    environment: item.environment_version,
  })))

const languageAllowed = computed(() => availableLanguages.value.some((item) => item.key === language.value))

const draftKey = computed(() => ({
  userId: store.user?.id ?? null,
  problemId: problem.value?.id ?? '',
  language: language.value,
  context: 'practice',
}))

function limitRows(p: ProblemDetail) {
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
    loadSource(staged.source)
  } else {
    loadSource()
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

async function load(slug: string): Promise<void> {
  const generation = ++loadGeneration
  submitEpoch += 1
  submitting.value = false
  activeSubmission.value = null
  submitter.reset()
  if (problem.value) flushDraft()
  loading.value = true
  errorMessage.value = ''
  notFound.value = false
  languageError.value = false
  versionStale.value = false
  refreshingStatement.value = false
  refreshError.value = ''
  submitError.value = ''
  problem.value = null
  try {
    const detail = await getProblem(slug)
    if (generation !== loadGeneration || String(route.params.slug) !== slug) return
    const langs = await getLanguages().catch(() => null)
    if (generation !== loadGeneration || String(route.params.slug) !== slug) return
    problem.value = detail
    languageError.value = langs === null
    languages.value = langs?.items ?? []
    const allowed = availableLanguages.value.map((item) => item.key)
    const requested = typeof route.query?.lang === 'string' ? route.query.lang : ''
    const localPref = loadPreferredLanguage(store.user?.id ?? null)
    const accountPref = store.user?.default_language ?? ''
    const preferred = allowed.includes(requested)
      ? requested
      : (localPref && allowed.includes(localPref) ? localPref : accountPref)
    language.value = preferred && allowed.includes(preferred) ? preferred : allowed[0] ?? ''
    restoreDraft()
  } catch (error) {
    if (generation !== loadGeneration || String(route.params.slug) !== slug) return
    if (error instanceof ApiError && error.code === 'PROBLEM_NOT_PUBLISHED') {
      notFound.value = true
    } else {
      errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
    }
  } finally {
    if (generation === loadGeneration && String(route.params.slug) === slug) {
      loading.value = false
    }
  }
}

function requireStatementRefresh(): void {
  versionStale.value = true
  submitError.value = ''
}

async function refreshStatement(): Promise<void> {
  const current = problem.value
  if (!versionStale.value || refreshingStatement.value || !current) return
  const generation = loadGeneration
  const ownsRefresh = () => generation === loadGeneration && route.params.slug === current.slug

  refreshingStatement.value = true
  refreshError.value = ''
  try {
    const detail = await getProblem(current.slug)
    if (!ownsRefresh()) return
    if (detail.id !== current.id || detail.version.id === current.version.id) {
      refreshError.value = '暂时无法取得这道题的最新题面。'
      return
    }
    problem.value = detail
    versionStale.value = false
    submitter.reset()
  } catch (error) {
    if (ownsRefresh()) {
      refreshError.value = error instanceof ApiError ? error.message : '更新题面失败，请重试。'
    }
  } finally {
    if (ownsRefresh()) refreshingStatement.value = false
  }
}

async function onSubmit(): Promise<void> {
  if (!problem.value || submitting.value || versionStale.value) return
  if (!languageAllowed.value) {
    submitError.value = '当前没有可用的语言，可刷新页面重试。'
    return
  }
  if (source.value.trim() === '') {
    submitError.value = '源码不能为空'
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
    slug: problem.value.slug,
    problemId: problem.value.id,
    versionId: problem.value.version.id,
    language: language.value,
    source: source.value,
  }
  const payload = {
    problem_id: attempt.problemId,
    problem_version_id: attempt.versionId,
    language_key: attempt.language,
    source_code: attempt.source,
  }
  const ownsAttempt = (): boolean =>
    !disposed &&
    attempt.epoch === submitEpoch &&
    store.sessionGeneration === attempt.session &&
    store.user?.id === attempt.userId &&
    String(route.params.slug) === attempt.slug &&
    problem.value?.id === attempt.problemId && problem.value.version.id === attempt.versionId

  submitting.value = true
  submitError.value = ''
  try {
    flushDraft()
    const accepted = await store.write((csrf) => {
      if (!ownsAttempt()) throw new StaleSubmissionError()
      return submitWithRetry(submitter, payload, (body, key) => {
        // 获取/刷新 CSRF 或网络重试后，操作可能已离开原账号/题目：此时不得发送旧 POST
        if (!ownsAttempt()) throw new StaleSubmissionError()
        return createSubmission(body, key, csrf, { notifyUnauthorized: false })
      })
    })
    if (!ownsAttempt()) return
    // 已收到 202：下一次主动提交即使内容相同也必须换新键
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
    if (error instanceof ApiError && error.code === 'PROBLEM_VERSION_CHANGED') {
      requireStatementRefresh()
      return
    }
    submitError.value = error instanceof ApiError ? error.message : '网络错误，提交未受理'
  } finally {
    if (attempt.epoch === submitEpoch) submitting.value = false
  }
}

watch(
  () => route.params.slug,
  (slug) => {
    if (typeof slug === 'string' && slug) void load(slug)
  },
  { immediate: true },
)

watch(
  [() => store.user?.id, () => store.sessionGeneration],
  ([id], [oldId]) => {
    submitEpoch += 1
    submitting.value = false
    submitError.value = ''
    activeSubmission.value = null
    submitter.reset()
    if (id === oldId || !problem.value) return
    flushDraft()
    restoreDraft()
  },
)

onBeforeUnmount(() => {
  disposed = true
  loadGeneration += 1
  submitEpoch += 1
  activeSubmission.value = null
})
</script>

<template>
  <section class="detail" :aria-busy="loading">
    <LoadingSkeleton v-if="loading && !problem" label="正在加载题面" :rows="5" />
    <el-result
      v-else-if="notFound"
      icon="warning"
      title="题目不存在或未发布"
      sub-title="该题目可能已归档，或尚未公开。"
    >
      <template #extra>
        <router-link to="/problems"><el-button type="primary">返回题库</el-button></router-link>
      </template>
    </el-result>

    <el-alert
      v-else-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    >
      <el-button size="small" @click="load(String(route.params.slug))">重试</el-button>
    </el-alert>

    <ProblemWorkspace v-else-if="problem" ref="workspace" :submission-id="activeSubmission?.submission_id">
      <template #heading>
        <header class="work-heading practice-heading">
          <h1 class="page-title">{{ problem.title }}</h1>
          <ProblemStudyActions :problem-id="problem.id" />
        </header>
      </template>

      <template #statement>
        <article class="statement">
          <header class="head">
            <div class="meta">
              <span class="diff-pill" :class="`diff-pill--${problem.difficulty}`">
                {{ DIFFICULTY_LABELS[problem.difficulty] }}
              </span>
              <span v-for="tag in problem.tags" :key="tag.id" class="topic-chip">
                {{ tag.name }}
              </span>
            </div>
            <p class="limits">
              <span v-for="row in limitRows(problem)" :key="row.label" class="limit-chip">
                <span class="limit-label">{{ row.label }}</span>
                <strong class="limit-value">{{ row.value }}</strong>
              </span>
            </p>
          </header>

          <ProblemStatement :markdown="statement" :samples="problem.samples"
            :attachment-base="practiceAttachmentPath(problem.slug, problem.version.id)" />
        </article>
      </template>

      <template #solutions="{ active }">
        <ProblemSolutions :key="problem.id" :slug="problem.slug" :active="active" :refresh-key="solutionRefresh" />
      </template>

      <template #editor>
        <div class="editor-head">
          <h2><OjIcon name="code" :size="16" />代码编辑器</h2>
          <el-select
            :model-value="language"
            size="small"
            class="lang-select"
            aria-label="编程语言"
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
          <el-button size="small" @click="load(String(route.params.slug))">重试</el-button>
        </el-alert>
        <el-alert v-else-if="!language" type="warning" :closable="false" title="此题当前没有可用的语言" />
        <CodeEditor v-if="language" v-model="source" :language="language" :height="392" @run="runCode" @submit="onSubmit" />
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
              :to="{ name: 'submissions', query: { mine: '1', problem_id: problem.id } }"
            ><OjIcon name="history" :size="14" />本题提交记录</router-link>
            <el-button v-if="recoverable" size="small" text
              :disabled="submitting" @click="restoreCandidate">恢复{{ recoverable.label }}</el-button>
            <el-button v-if="undoSource !== null" size="small" text @click="undoRestore">撤销恢复</el-button>
            <el-button class="oj-pressable" :disabled="versionStale || !languageAllowed" @click="runCode"><OjIcon name="play" :size="14" />运行代码</el-button>
            <el-button
              type="primary"
              class="oj-pressable"
              :loading="submitting"
              :disabled="submitting || versionStale || !languageAllowed"
              @click="onSubmit"
            ><OjIcon v-if="!submitting" name="send" :size="14" />提交</el-button>
          </div>
          <p v-if="!store.isAuthenticated" class="login-hint">
            <router-link :to="{ name: 'login', query: { next: route.fullPath } }" @click="prepareAnonymousDraft">
              登录后提交
            </router-link>
          </p>
          <div v-if="versionStale" class="version-stale" role="status">
            <p><OjIcon name="alert" :size="15" />{{ refreshError || '题目已更新，代码会保留。请更新题面后再运行或提交。' }}</p>
            <el-button size="small" :loading="refreshingStatement" @click="refreshStatement">更新题面</el-button>
          </div>
          <p v-else-if="language && !languageAllowed" class="submit-error">站点已停用当前语言，请选择其他语言。原代码仍可复制。</p>
          <el-alert
            v-if="submitError"
            type="error"
            :closable="false"
            :title="submitError"
            class="submit-error"
          />
        </div>
      </template>

      <template #trial>
        <PracticeTrial
          v-if="language" ref="trial"
          :slug="problem.slug" :version-id="problem.version.id" :language="language" :source="source" :samples="problem.samples"
          :disabled="versionStale || !languageAllowed"
          @login="prepareAnonymousDraft"
          @version-changed="requireStatementRefresh"
        />

      </template>

      <template #result>
        <InlineSubmissionResult
          v-if="activeSubmission"
          :key="`${activeSubmission.submission_id}-${store.user?.id ?? 'anon'}`"
          :submission-id="activeSubmission.submission_id"
          context="practice"
          :initial-state="activeSubmission.state"
          :initial-verdict="activeSubmission.verdict"
          :owner-id="store.user?.id ?? null"
          @accepted="solutionRefresh += 1"
        />
      </template>
    </ProblemWorkspace>
  </section>
</template>

<style scoped>
.detail {
  min-height: 240px;
}

.practice-heading {
  display: flex;
  justify-content: space-between;
  align-items: end;
  flex-wrap: wrap;
  gap: 12px 20px;
}

.practice-heading .page-title {
  margin: 0;
}

.diff-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.5;
}

.diff-pill--easy {
  background: var(--easy-soft);
  color: var(--easy);
}

.diff-pill--medium {
  background: var(--medium-soft);
  color: var(--medium);
}

.diff-pill--hard {
  background: var(--hard-soft);
  color: var(--hard);
}

.topic-chip {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--subtle);
  color: var(--ink-secondary);
  font-size: 12px;
  font-weight: 500;
}

.limits {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 10px 0 0;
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

.version-stale {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 10px;
  padding: 10px 12px;
  border: 1px solid color-mix(in srgb, var(--warn) 32%, transparent);
  border-radius: var(--radius-sm);
  background: var(--warn-soft);
  color: var(--warn);
  font-size: 13px;
}

.version-stale p {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 0;
}

.submit-error {
  margin-top: 10px;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 13px;
}
</style>
