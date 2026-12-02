<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { renderMarkdown } from '@/api/markdown'
import {
  DIFFICULTY_LABELS,
  LANGUAGE_LABELS,
  getProblem,
  type ProblemDetail,
} from '@/api/problems'
import { createSubmission, type SubmissionAccepted } from '@/api/submissions'
import { getLanguages, type Language } from '@/api/users'
import CodeEditor from '@/components/CodeEditor.vue'
import InlineSubmissionResult from '@/components/InlineSubmissionResult.vue'
import ProblemSolutions from '@/components/ProblemSolutions.vue'
import ProblemStudyActions from '@/components/ProblemStudyActions.vue'
import PracticeTrial from '@/components/PracticeTrial.vue'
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
const problem = ref<ProblemDetail | null>(null)
const languages = ref<Language[]>([])
const language = ref('')
const source = ref('')
const submitting = ref(false)
const submitError = ref('')
const activeSubmission = ref<SubmissionAccepted | null>(null)
const solutionRefresh = ref(0)

class StaleSubmissionError extends Error {}

const submitter = new IdempotentSubmitter()
let submitEpoch = 0
let disposed = false
let loadGeneration = 0

const statementHtml = computed(() => renderMarkdown(problem.value?.statement_md))
const inputSpecHtml = computed(() => renderMarkdown(problem.value?.input_spec_md))
const outputSpecHtml = computed(() => renderMarkdown(problem.value?.output_spec_md))
const hintHtml = computed(() => renderMarkdown(problem.value?.hint_md))

const availableLanguages = computed(() => {
  const allowed = problem.value?.allowed_languages ?? []
  return allowed.flatMap((key) => {
    const found = languages.value.find((item) => item.language_key === key && item.enabled)
    return found ? [{ key, label: found.display_name, environment: found.environment_version }] : []
  })
})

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

async function copy(text: string, label: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success(`${label}已复制`)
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
    loadSource(problem.value.slug, staged.source)
  } else {
    loadSource(problem.value.slug)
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
  problem.value = null
  try {
    const detail = await getProblem(slug)
    if (generation !== loadGeneration || String(route.params.slug) !== slug) return
    const langs = await getLanguages().catch(() => ({ items: [] as Language[] }))
    if (generation !== loadGeneration || String(route.params.slug) !== slug) return
    problem.value = detail
    languages.value = langs.items
    const allowed = availableLanguages.value.map((item) => item.key)
    const requested = typeof route.query?.lang === 'string' ? route.query.lang : ''
    const preferred = allowed.includes(requested) ? requested : loadPreferredLanguage(store.user?.id ?? null)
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

async function onSubmit(): Promise<void> {
  if (!problem.value || submitting.value) return
  if (!language.value) {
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
    language: language.value,
    source: source.value,
  }
  const payload = {
    problem_id: attempt.problemId,
    language_key: attempt.language,
    source_code: attempt.source,
  }
  const ownsAttempt = (): boolean =>
    !disposed &&
    attempt.epoch === submitEpoch &&
    store.sessionGeneration === attempt.session &&
    store.user?.id === attempt.userId &&
    String(route.params.slug) === attempt.slug &&
    problem.value?.id === attempt.problemId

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

const saveOnPageHide = () => flushDraft()
onMounted(() => window.addEventListener('pagehide', saveOnPageHide))
onBeforeUnmount(() => {
  window.removeEventListener('pagehide', saveOnPageHide)
  flushDraft()
  disposed = true
  loadGeneration += 1
  submitEpoch += 1
  activeSubmission.value = null
})
</script>

<template>
  <section v-loading="loading" class="detail">
    <el-result
      v-if="notFound"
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

    <ProblemWorkspace v-else-if="problem" :submission-id="activeSubmission?.submission_id">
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
              <el-tag
                size="small"
                :type="problem.difficulty === 'easy' ? 'success' : problem.difficulty === 'hard' ? 'danger' : 'warning'"
              >
                {{ DIFFICULTY_LABELS[problem.difficulty] }}
              </el-tag>
              <el-tag v-for="tag in problem.tags" :key="tag.id" size="small" type="info">
                {{ tag.name }}
              </el-tag>
            </div>
            <p class="limits">
              <span v-for="row in limitRows(problem)" :key="row.label" class="limit">
                {{ row.label }}：{{ row.value }}
              </span>
            </p>
            <p class="languages">
              支持语言：
              <el-tag
                v-for="lang in problem.allowed_languages"
                :key="lang"
                size="small"
                effect="plain"
              >
                {{ LANGUAGE_LABELS[lang] ?? lang }}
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

      <template #solutions="{ active }">
        <ProblemSolutions :key="problem.id" :slug="problem.slug" :active="active" :refresh-key="solutionRefresh" />
      </template>

      <template #editor>
        <div class="editor-head">
          <h2>代码编辑器</h2>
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
              :disabled="submitting || !language"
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
        <PracticeTrial
          v-if="language"
          :slug="problem.slug" :language="language" :source="source" :samples="problem.samples"
          @login="prepareAnonymousDraft"
        />
        <el-alert v-else type="warning" :closable="false" title="当前没有可用的语言，可刷新页面重试。" />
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
