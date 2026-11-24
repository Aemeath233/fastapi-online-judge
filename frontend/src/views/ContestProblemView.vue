<script setup lang="ts">
import { ElMessage } from 'element-plus'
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
import { renderMarkdown } from '@/api/markdown'
import { LANGUAGE_LABELS } from '@/api/problems'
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
const contest = ref<ContestDetail | null>(null)
const problem = ref<ContestProblemDetail | null>(null)
const languages = ref<Language[]>([])
const language = ref('')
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
  return allowed.map((key) => {
    const found = languages.value.find((item) => item.language_key === key)
    return {
      key,
      label: found?.display_name ?? LANGUAGE_LABELS[key] ?? key,
      environment: found?.environment_version ?? '',
    }
  })
})

const draftKey = computed<DraftKey>(() => ({
  userId: store.user?.id ?? null,
  problemId: problem.value?.slug ?? label.value,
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

function snapshotKey(userId: string | null = store.user?.id ?? null): DraftKey {
  return {
    userId,
    problemId: problem.value?.slug ?? label.value,
    language: language.value,
    context: draftContext.value,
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
  // 定时器捕获键与源码快照，避免延迟执行时落进另一个上下文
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
  const snapshot = pendingSave ?? (key ? { key, source: source.value } : null)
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

async function load(id: string, problemLabel: string): Promise<void> {
  const generation = ++loadGeneration
  submitEpoch += 1
  submitting.value = false
  activeSubmission.value = null
  submitter.reset()
  if (problem.value) flushDraft(snapshotKey())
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
    const allowed = problemDetail.allowed_languages.filter((key) =>
      contestDetail.allowed_languages.includes(key),
    )
    const preferred = loadPreferredLanguage(store.user?.id ?? null)
    language.value = preferred && allowed.includes(preferred) ? preferred : allowed[0] ?? ''
    loadSource()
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
    flushDraft(snapshotKey())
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
    flushDraft({ ...snapshotKey(), userId: oldId ?? null })
    loadSource()
  },
)

watch(source, (value) => {
  if (!problem.value) return
  scheduleSave({ ...draftKey.value }, value)
})

onBeforeUnmount(() => {
  if (problem.value) flushDraft(snapshotKey())
  clearSaveTimer()
  disposed = true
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

    <div v-else-if="problem" class="layout">
      <article class="statement">
        <header class="head">
          <h2>{{ label }}. {{ problem.title }}</h2>
          <p class="meta">
            比赛：<router-link :to="`/contests/${contestId}`">{{ contest?.title }}</router-link>
            <span class="divider">·</span>
            <el-tag size="small" effect="plain">比赛题 {{ label }}</el-tag>
          </p>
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

      <aside class="editor-panel">
        <div class="editor-head">
          <h3>代码</h3>
          <el-select
            :model-value="language"
            size="small"
            class="lang-select"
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
        <CodeEditor v-model="source" :language="language" :height="460" />
        <p class="draft-hint">{{ draftHint }}</p>
        <div class="editor-actions">
          <el-button size="small" :disabled="submitting" @click="clearLocalDraft">
            清空草稿
          </el-button>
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
          :key="`${activeSubmission.submission_id}-${contestId}-${label}-${store.user?.id ?? 'anon'}`"
          :submission-id="activeSubmission.submission_id"
          context="contest"
          :contest-id="contestId"
          :initial-state="activeSubmission.state"
          :initial-verdict="activeSubmission.verdict"
          :owner-id="store.user?.id ?? null"
        />
      </aside>
    </div>
  </section>
</template>

<style scoped>
.contest-problem {
  min-height: 240px;
}

.state {
  margin-bottom: 12px;
}

.alert-actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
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
  margin: 0;
  font-size: 13px;
  color: #4e5969;
}

.meta a {
  color: #165dff;
  text-decoration: none;
}

.divider {
  margin: 0 6px;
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
