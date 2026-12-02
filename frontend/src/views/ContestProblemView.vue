<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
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
import { renderMarkdown } from '@/api/markdown'
import { getLanguages, type Language } from '@/api/users'
import CodeEditor from '@/components/CodeEditor.vue'
import InlineSubmissionResult from '@/components/InlineSubmissionResult.vue'
import ProblemWorkspace from '@/components/ProblemWorkspace.vue'
import {
  consumeAnonymousDraft,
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

const contestId = computed(() => String(route.params.id ?? ''))
const label = computed(() => String(route.params.label ?? ''))
// 优先使用已加载题面绑定的比赛 ID：路由切换后、新题面返回前，
// 旧草稿仍按旧比赛上下文保存，避免写进新比赛的草稿键
const draftContext = computed(() => `contest:${problem.value?.contest_id ?? contestId.value}`)

const statementHtml = computed(() => renderMarkdown(problem.value?.statement_md))
const inputSpecHtml = computed(() => renderMarkdown(problem.value?.input_spec_md))
const outputSpecHtml = computed(() => renderMarkdown(problem.value?.output_spec_md))
const hintHtml = computed(() => renderMarkdown(problem.value?.hint_md))

const availableLanguages = computed(() => {
  const problemAllowed = problem.value?.allowed_languages ?? []
  const contestAllowed = contest.value?.allowed_languages ?? []
  const allowed = problemAllowed.filter((key) => contestAllowed.includes(key))
  return allowed.flatMap((key) => {
    const found = languages.value.find((item) => item.language_key === key && item.enabled)
    return found ? [{ key, label: found.display_name, environment: found.environment_version }] : []
  })
})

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

async function copy(text: string, labelText: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success(`${labelText}已复制`)
  } catch {
    ElMessage.warning('复制失败，请手动选择文本')
  }
}

const {
  draftHint, confirmingClear, undoSource, recoverable, flushDraft, loadSource,
  clearLocalDraft, undoClear, restoreCandidate,
} = useProblemDraft(source, () => problem.value && language.value ? draftKey.value : null)

function restoreDraft(): void {
  if (!problem.value) return
  const staged = store.isAuthenticated
    ? consumeAnonymousDraft(problem.value.id, draftKey.value.context)
    : undefined
  if (staged && availableLanguages.value.some((item) => item.key === staged.language)) {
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
  restoreDraft()
}

async function load(id: string, problemLabel: string): Promise<void> {
  const generation = ++loadGeneration
  submitEpoch += 1
  submitting.value = false
  activeSubmission.value = null
  submitter.reset()
  if (problem.value) flushDraft()
  loading.value = true
  errorMessage.value = ''
  notFound.value = false
  contest.value = null
  problem.value = null
  try {
    const [contestDetail, problemDetail, languageList] = await Promise.all([
      getContest(id),
      getContestProblem(id, problemLabel),
      getLanguages().catch(() => ({ items: [] as Language[] })),
    ])
    if (disposed || generation !== loadGeneration) return
    if (String(route.params.id) !== id || String(route.params.label) !== problemLabel) return
    contest.value = contestDetail
    problem.value = problemDetail
    languages.value = languageList.items
    const allowed = availableLanguages.value.map((item) => item.key)
    const preferred = loadPreferredLanguage(store.user?.id ?? null)
    language.value = preferred && allowed.includes(preferred) ? preferred : allowed[0] ?? ''
    restoreDraft()
  } catch (error) {
    if (disposed || generation !== loadGeneration) return
    if (error instanceof ApiError && error.code === 'NOT_FOUND') {
      notFound.value = true
    } else {
      errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
    }
  } finally {
    if (!disposed && generation === loadGeneration) loading.value = false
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
  () => [route.params.id, route.params.label] as const,
  ([id, problemLabel]) => {
    if (typeof id === 'string' && id && typeof problemLabel === 'string' && problemLabel) {
      void load(id, problemLabel)
    }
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

function saveOnPageHide(): void {
  if (problem.value) flushDraft()
}
onMounted(() => window.addEventListener('pagehide', saveOnPageHide))
onBeforeUnmount(() => {
  window.removeEventListener('pagehide', saveOnPageHide)
  if (problem.value) flushDraft()
  disposed = true
  loadGeneration += 1
  submitEpoch += 1
  activeSubmission.value = null
})
</script>

<template>
  <section v-loading="loading" class="contest-problem">
    <el-result
      v-if="notFound"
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
        <header class="work-heading">
          <router-link :to="{ name: 'contest-detail', params: { id: contestId } }">{{ contest?.title ?? '返回比赛' }}</router-link>
          <h1 class="page-title">{{ label }}. {{ problem.title }}</h1>
        </header>
      </template>

      <template #statement>
        <article class="statement">
          <header class="head">
            <p class="limits">
              <span v-for="row in limitRows(problem)" :key="row.label" class="limit">
                {{ row.label }}：{{ row.value }}
              </span>
            </p>
            <p class="languages">
              可用语言：
              <el-tag
                v-for="lang in availableLanguages"
                :key="lang.key"
                size="small"
                effect="plain"
              >
                {{ lang.label }}
              </el-tag>
            </p>
          </header>

          <section class="block">
            <h3>题目描述</h3>
            <div class="markdown" v-html="statementHtml" />
          </section>
          <section class="block">
            <h3>输入格式</h3>
            <div class="markdown" v-html="inputSpecHtml" />
          </section>
          <section class="block">
            <h3>输出格式</h3>
            <div class="markdown" v-html="outputSpecHtml" />
          </section>

          <section v-if="problem.samples.length" class="block">
            <h3>样例</h3>
            <el-card
              v-for="sample in problem.samples"
              :key="sample.ordinal"
              class="sample"
              shadow="never"
            >
              <div class="sample-head">
                <strong>样例 {{ sample.ordinal }}</strong>
                <div class="sample-actions">
                  <el-button size="small" @click="copy(sample.input, '输入')">复制输入</el-button>
                  <el-button size="small" @click="copy(sample.output, '输出')">复制输出</el-button>
                </div>
              </div>
              <div class="sample-body">
                <div>
                  <p class="caption">输入</p>
                  <pre>{{ sample.input }}</pre>
                </div>
                <div>
                  <p class="caption">输出</p>
                  <pre>{{ sample.output }}</pre>
                </div>
              </div>
              <p v-if="sample.explanation" class="explanation">说明：{{ sample.explanation }}</p>
            </el-card>
          </section>

          <section v-if="problem.hint_md" class="block">
            <h3>提示</h3>
            <div class="markdown" v-html="hintHtml" />
          </section>
        </article>
      </template>

      <template #editor>
        <div class="editor-head">
          <h2>代码编辑器</h2>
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
        <el-alert
          v-if="availableLanguages.length === 0"
          type="warning"
          :closable="false"
          title="当前比赛与题目没有共同允许的语言"
        />
        <CodeEditor v-model="source" :language="language" :height="392" />
        <details v-if="recoverable" class="draft-recovery">
          <summary>{{ recoverable.label }}</summary>
          <pre>{{ recoverable.source }}</pre>
          <el-button size="small" @click="restoreCandidate">用作当前草稿</el-button>
        </details>
        <div class="editor-footer">
          <p v-if="draftHint" class="draft-hint" role="status">{{ draftHint }}</p>
          <div class="editor-actions">
            <template v-if="confirmingClear">
              <el-button size="small" @click="confirmingClear = false">取消清空</el-button>
              <el-button size="small" :disabled="submitting" @click="clearLocalDraft">确认清空</el-button>
            </template>
            <el-button v-else size="small" :disabled="submitting || !language" @click="confirmingClear = true">
              清空草稿
            </el-button>
            <el-button v-if="undoSource !== null" size="small" @click="undoClear">恢复原稿</el-button>
            <el-button
              type="primary"
              :loading="submitting"
              :disabled="submitting || availableLanguages.length === 0"
              @click="onSubmit"
            >
              提交
            </el-button>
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

.draft-recovery {
  margin: 12px;
}

.draft-recovery pre {
  max-height: 12rem;
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
