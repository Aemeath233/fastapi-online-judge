<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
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
import {
  LANGUAGE_TEMPLATES,
  clearDraft,
  loadDraft,
  loadPreferredLanguage,
  saveDraft,
  savePreferredLanguage,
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
const language = ref('cpp17')
const source = ref('')
const submitting = ref(false)
const submitError = ref('')
const draftHint = ref('')
const activeSubmission = ref<SubmissionAccepted | null>(null)

class StaleSubmissionError extends Error {}

const submitter = new IdempotentSubmitter()
let submitEpoch = 0
let saveTimer: ReturnType<typeof setTimeout> | null = null
let pendingSave: { key: DraftKey; source: string } | null = null
let disposed = false
let loadGeneration = 0

const statementHtml = computed(() => renderMarkdown(problem.value?.statement_md))
const inputSpecHtml = computed(() => renderMarkdown(problem.value?.input_spec_md))
const outputSpecHtml = computed(() => renderMarkdown(problem.value?.output_spec_md))
const hintHtml = computed(() => renderMarkdown(problem.value?.hint_md))

const availableLanguages = computed(() => {
  const allowed = problem.value?.allowed_languages ?? []
  return allowed.map((key) => {
    const found = languages.value.find((item) => item.language_key === key)
    return {
      key,
      label: found?.display_name ?? LANGUAGE_LABELS[key] ?? key,
      environment: found?.environment_version ?? '',
    }
  })
})

const draftKey = computed(() => ({
  userId: store.user?.id ?? null,
  problemId: problem.value?.slug ?? '',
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

function snapshotKey(userId: string | null = store.user?.id ?? null): DraftKey {
  return {
    userId,
    problemId: problem.value?.slug ?? '',
    language: language.value,
    context: 'practice',
  }
}

function clearSaveTimer(): void {
  if (saveTimer !== null) clearTimeout(saveTimer)
  saveTimer = null
  pendingSave = null
}

function loadSource(): void {
  if (!problem.value) return
  clearSaveTimer()
  const draft = loadDraft(draftKey.value)
  source.value = draft ?? LANGUAGE_TEMPLATES[language.value] ?? ''
  draftHint.value = draft !== null ? '已恢复本地草稿' : ''
}

function scheduleSave(key: DraftKey, value: string): void {
  if (disposed) return
  if (saveTimer !== null) clearTimeout(saveTimer)
  // 定时器捕获键与源码快照，避免延迟执行时读取到另一个上下文
  pendingSave = { key, source: value }
  saveTimer = setTimeout(() => {
    saveTimer = null
    const snapshot = pendingSave
    pendingSave = null
    if (disposed || !snapshot) return
    saveDraft(snapshot.key, snapshot.source)
    draftHint.value = '草稿已自动保存到本机'
  }, 400)
}

function flushDraft(key?: DraftKey): void {
  if (saveTimer !== null) {
    clearTimeout(saveTimer)
    saveTimer = null
  }
  const snapshot = pendingSave ?? (key || problem.value ? { key: key ?? snapshotKey(), source: source.value } : null)
  pendingSave = null
  if (snapshot) saveDraft(snapshot.key, snapshot.source)
}

function clearLocalDraft(): void {
  clearSaveTimer()
  clearDraft(draftKey.value)
  source.value = LANGUAGE_TEMPLATES[language.value] ?? ''
  draftHint.value = '草稿已清空'
}

function onLanguageChange(value: string): void {
  // 切换语言前先按旧键保存当前源码，再加载新语言草稿
  flushDraft(snapshotKey())
  savePreferredLanguage(store.user?.id ?? null, value)
  language.value = value
  loadSource()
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
    const allowed = detail.allowed_languages
    const preferred = loadPreferredLanguage(store.user?.id ?? null)
    language.value = preferred && allowed.includes(preferred) ? preferred : allowed[0] ?? 'cpp17'
    loadSource()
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
  if (source.value.trim() === '') {
    submitError.value = '源码不能为空'
    return
  }
  if (!store.isAuthenticated) {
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
    ElMessage.success('提交已受理')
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
    flushDraft({ ...snapshotKey(), userId: oldId ?? null })
    loadSource()
  },
)

watch(source, (value) => {
  scheduleSave({ ...draftKey.value }, value)
})

onBeforeUnmount(() => {
  flushDraft()
  clearSaveTimer()
  disposed = true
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

    <div v-else-if="problem" class="layout">
      <article class="statement">
        <header class="head">
          <h2>{{ problem.title }}</h2>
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

      <aside class="editor-panel">
        <div class="editor-head">
          <h3>代码</h3>
          <el-select
            :model-value="language"
            size="small"
            class="lang-select"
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
        <CodeEditor v-model="source" :language="language" :height="460" />
        <p class="draft-hint">{{ draftHint }}</p>
        <div class="editor-actions">
          <el-button size="small" :disabled="submitting" @click="clearLocalDraft">
            清空草稿
          </el-button>
          <el-button
            type="primary"
            :loading="submitting"
            :disabled="submitting"
            @click="onSubmit"
          >
            提交
          </el-button>
        </div>
        <p v-if="!store.isAuthenticated" class="login-hint">
          <router-link :to="{ name: 'login', query: { next: route.fullPath } }">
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
        <InlineSubmissionResult
          v-if="activeSubmission"
          :key="`${activeSubmission.submission_id}-${store.user?.id ?? 'anon'}`"
          :submission-id="activeSubmission.submission_id"
          context="practice"
          :initial-state="activeSubmission.state"
          :initial-verdict="activeSubmission.verdict"
          :owner-id="store.user?.id ?? null"
        />
      </aside>
    </div>
  </section>
</template>

<style scoped>
.detail {
  min-height: 240px;
}

.layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 440px;
  gap: 20px;
  align-items: start;
}

.statement,
.editor-panel {
  min-width: 0;
}

.head h2 {
  margin: 0 0 8px;
}

.meta {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.limits,
.languages {
  margin: 10px 0 0;
  font-size: 13px;
  color: #4e5969;
}

.limit {
  margin-right: 16px;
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

.markdown :deep(h1),
.markdown :deep(h2),
.markdown :deep(h3) {
  font-size: 16px;
}

.markdown :deep(p) {
  line-height: 1.8;
  margin: 8px 0;
}

.markdown :deep(pre) {
  background: #f6f7f9;
  padding: 12px;
  border-radius: 6px;
  overflow: auto;
}

.sample {
  margin-bottom: 12px;
}

.sample-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.sample-body {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-top: 8px;
}

.sample-body pre {
  margin: 0;
  background: #f6f7f9;
  padding: 10px;
  border-radius: 6px;
  min-height: 48px;
  white-space: pre-wrap;
  word-break: break-all;
}

.caption {
  margin: 0 0 6px;
  font-size: 13px;
  color: #4e5969;
}

.explanation {
  margin: 10px 0 0;
  font-size: 13px;
  color: #4e5969;
}

.state {
  margin-bottom: 12px;
}

.editor-panel {
  position: sticky;
  top: 72px;
  background: #fff;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  padding: 16px;
}

.editor-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.editor-head h3 {
  margin: 0;
  font-size: 16px;
}

.lang-select {
  width: 140px;
}

.env-hint,
.draft-hint {
  margin: 6px 0;
  font-size: 12px;
  color: #86909c;
  min-height: 16px;
}

.editor-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 8px;
}

.login-hint {
  margin: 8px 0 0;
  font-size: 13px;
}

.submit-error {
  margin-top: 10px;
}

@media (max-width: 900px) {
  .layout {
    grid-template-columns: 1fr;
  }

  .editor-panel {
    position: static;
  }

  .sample-body {
    grid-template-columns: 1fr;
  }
}
</style>
