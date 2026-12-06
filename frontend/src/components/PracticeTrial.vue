<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, useId, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import type { ProblemDetail } from '@/api/problems'
import { getTrialRun, startTrialRun, type TrialRunRequest, type TrialRunResult } from '@/api/trialRuns'
import OjIcon from '@/components/OjIcon.vue'
import { isResultAccessError, useRunPolling } from '@/composables/runPolling'
import { useAuthStore } from '@/stores/auth'

type TrialSample = Pick<ProblemDetail['samples'][number], 'ordinal' | 'input'>

const props = defineProps<{ slug: string; versionId: string; language: string; source: string; samples: TrialSample[]; disabled?: boolean }>()
const emit = defineEmits<{ login: []; versionChanged: [] }>()
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const id = useId()
const selectedOrdinal = ref(props.samples[0]?.ordinal)
const selectedSample = computed(() => props.samples.find((sample) => sample.ordinal === selectedOrdinal.value))
const input = ref(selectedSample.value?.input ?? '')
const sampleToRun = computed(() => selectedSample.value?.input === input.value ? selectedSample.value : undefined)
const activeId = ref('')
const submitting = ref(false)
const result = shallowRef<TrialRunResult | null>(null)
const error = ref('')
const pollFailed = ref(false)
const snapshot = shallowRef<TrialRunRequest | null>(null)
const runInput = computed<TrialRunRequest>(() => ({
  language_key: props.language,
  source_code: props.source,
  problem_version_id: props.versionId,
  ...(sampleToRun.value
    ? { mode: 'samples', sample_ordinal: sampleToRun.value.ordinal, custom_input: '' }
    : { mode: 'custom', custom_input: input.value }),
}))
const stale = computed(() => {
  const previous = snapshot.value
  const current = runInput.value
  return previous !== null && (previous.language_key !== current.language_key ||
    previous.source_code !== current.source_code || previous.problem_version_id !== current.problem_version_id || previous.mode !== current.mode ||
    previous.sample_ordinal !== current.sample_ordinal || previous.custom_input !== current.custom_input)
})
let generation = 0

const labels = {
  MATCH: '与预期一致', MISMATCH: '与预期不一致', OK: '运行完成',
  RE: '运行错误', TLE: '运行超时', MLE: '内存超限', OLE: '输出超限',
}
const inputTooLarge = computed(() => !sampleToRun.value && new TextEncoder().encode(input.value).length > 16384)

function finished(value: TrialRunResult): boolean {
  return value.state !== 'QUEUED' && value.state !== 'RUNNING'
}

const { start, stop, dispose, polling } = useRunPolling<TrialRunResult>({
  fetcher: (signal) => getTrialRun(activeId.value, signal),
  isTerminal: finished,
  fastMs: 900,
  onData: (value) => {
    if (value.id !== activeId.value) return
    result.value = value
    error.value = ''
    pollFailed.value = false
  },
  onError: (cause, willRetry) => {
    if (cause instanceof ApiError && cause.status === 401) {
      auth.expireSession()
      return
    }
    if (isResultAccessError(cause)) {
      activeId.value = ''
      result.value = null
    } else {
      pollFailed.value = !willRetry
    }
    error.value = cause instanceof ApiError ? cause.message : '暂时无法获取运行结果'
  },
})

const working = computed(() => submitting.value || polling.value)

function retryResult() {
  if (!working.value && activeId.value && pollFailed.value) start()
}

function restoreSample() {
  input.value = selectedSample.value?.input ?? ''
}

function selectSample(event: Event) {
  selectedOrdinal.value = Number((event.currentTarget as HTMLSelectElement).value)
  restoreSample()
}

async function run() {
  if (props.disabled || working.value || inputTooLarge.value || !props.language) return
  if (!auth.isAuthenticated) {
    emit('login')
    void router.push({ name: 'login', query: { next: route.fullPath } })
    return
  }
  if (!props.source.trim()) {
    error.value = '请先在代码编辑器中填写代码。'
    return
  }
  const ticket = generation
  const user = auth.user?.id
  const session = auth.sessionGeneration
  const slug = props.slug
  const body = runInput.value
  const current = () => ticket === generation && user === auth.user?.id &&
    session === auth.sessionGeneration && slug === props.slug && body.problem_version_id === props.versionId
  submitting.value = true
  snapshot.value = body
  activeId.value = ''
  result.value = null
  error.value = ''
  pollFailed.value = false
  try {
    const accepted = await auth.write((csrf) => current() && !props.disabled
      ? startTrialRun(slug, body, csrf, { notifyUnauthorized: current })
      : Promise.resolve(null))
    if (!current() || !accepted) return
    activeId.value = accepted.id
    start()
  } catch (cause) {
    if (!current()) return
    if (cause instanceof ApiError && cause.code === 'PROBLEM_VERSION_CHANGED') {
      emit('versionChanged')
    } else {
      error.value = cause instanceof ApiError ? cause.message : '无法运行代码'
    }
  } finally {
    if (current()) submitting.value = false
  }
}

defineExpose({ run })

watch(
  [() => props.slug, () => props.versionId, () => props.samples, () => auth.user?.id, () => auth.sessionGeneration],
  ([slug, , , user, session], [oldSlug, , oldSamples, oldUser, oldSession]) => {
    generation += 1
    stop()
    const scopeChanged = slug !== oldSlug || user !== oldUser || session !== oldSession
    const previousSample = oldSamples.find((sample) => sample.ordinal === selectedOrdinal.value)
    const usingSample = input.value === (previousSample?.input ?? '')
    if (scopeChanged || !selectedSample.value) selectedOrdinal.value = props.samples[0]?.ordinal
    if (scopeChanged || usingSample) restoreSample()
    activeId.value = ''
    submitting.value = false
    result.value = null
    error.value = ''
    pollFailed.value = false
    snapshot.value = null
  },
)

onBeforeUnmount(() => { generation += 1; dispose() })
</script>

<template>
  <section class="practice-trial" aria-label="代码运行">
    <form class="trial-form" @submit.prevent="run">
      <div class="trial-head">
        <label :for="`${id}-input`">输入</label>
        <select
          v-if="samples.length > 1"
          aria-label="选择样例"
          :value="selectedOrdinal"
          @change="selectSample"
        >
          <option v-for="sample in samples" :key="sample.ordinal" :value="sample.ordinal">
            样例 {{ sample.ordinal }}
          </option>
        </select>
        <button
          v-if="selectedSample && !sampleToRun"
          class="sample-reset"
          type="button"
          @click="restoreSample"
        >恢复样例</button>
        <button class="oj-button run-button" type="submit" :disabled="disabled || working || inputTooLarge || !language">
          <OjIcon name="play" :size="13" />
          <span>{{ working ? '运行中…' : '运行' }}</span>
        </button>
      </div>
      <textarea :id="`${id}-input`" v-model="input" rows="2" spellcheck="false" />
      <p class="hint">单个输入最多运行 3 秒，最多输出 64 KiB，也受题目本身的限制。</p>
      <p v-if="inputTooLarge" class="error" role="alert">输入最多 16 KiB。</p>
    </form>
    <p v-if="working" class="running-status" role="status">
      <span class="running-dot" aria-hidden="true" />
      <span>{{ result?.state === 'RUNNING' ? '代码运行中…' : '等待运行…' }}</span>
    </p>
    <p v-if="stale && (working || result)" class="hint" role="status">此结果对应上次运行时的代码、语言和输入。重新运行可更新结果。</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <button v-if="pollFailed && activeId && !working" class="oj-button" type="button" @click="retryResult">重试获取结果</button>
    <template v-if="result">
      <p v-if="result.state === 'FAILED'" class="error" role="alert">{{ result.message ?? '运行失败' }}</p>
      <section v-if="result.state === 'COMPILE_ERROR'" class="outcome outcome--error oj-stagger" style="--stagger: 0">
        <h3>编译失败</h3>
        <pre>{{ result.compile_output || '编译没有返回诊断信息。' }}</pre>
      </section>
      <article
        v-for="(item, index) in result.cases"
        :key="item.ordinal"
        class="outcome oj-stagger"
        :class="item.status === 'MATCH' || item.status === 'OK' ? 'outcome--ok' : 'outcome--error'"
        :style="{ '--stagger': index }"
      >
        <header class="case-head">
          <h3>{{ result.mode === 'samples' && samples.length > 1 ? `样例 ${item.ordinal} 输出` : '输出' }}</h3>
          <span class="case-badge" :class="item.status === 'MATCH' || item.status === 'OK' ? 'good' : 'error'">
            <OjIcon :name="item.status === 'MATCH' || item.status === 'OK' ? 'check-circle' : 'alert'" :size="13" />
            <span>{{ labels[item.status] }} · {{ item.time_ms }} ms</span>
          </span>
        </header>
        <p v-if="item.truncated" class="hint">内容较长，部分文本已省略。</p>
        <div class="values" :class="{ 'with-expected': item.expected !== null }">
          <section v-if="item.expected !== null"><h4>预期输出</h4><pre>{{ item.expected || '（空）' }}</pre></section>
          <section>
            <h4 v-if="item.expected !== null">实际输出</h4>
            <pre aria-label="实际输出">{{ item.stdout || '（空）' }}</pre>
          </section>
          <section v-if="item.stderr" class="stderr"><h4>标准错误</h4><pre>{{ item.stderr }}</pre></section>
        </div>
      </article>
    </template>
  </section>
</template>

<style scoped>
.practice-trial {
  padding: 14px;
  overflow-wrap: anywhere;
}

.trial-head,
.case-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.case-head {
  justify-content: space-between;
}

.trial-head label {
  font-weight: 700;
  font-size: 0.9rem;
}

.practice-trial .oj-button {
  min-height: 34px;
  padding: 6px 12px;
  cursor: pointer;
}

.run-button {
  margin-inline-start: auto;
  background: var(--accent-soft);
  border-color: var(--easy-border);
  color: var(--accent-strong);
}

.run-button:hover:not(:disabled) {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--on-accent);
}

.practice-trial .oj-button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.trial-form {
  display: grid;
  gap: 8px;
}

.trial-head select {
  min-height: 32px;
  padding-inline: 8px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--subtle);
  color: var(--ink);
  font-size: 0.8125rem;
}

.sample-reset {
  min-height: 32px;
  padding: 0 6px;
  border: 0;
  background: transparent;
  color: var(--accent);
  font-size: 0.8125rem;
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 3px;
  cursor: pointer;
}

.trial-form textarea {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  padding: 9px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--subtle);
  color: var(--ink);
  font: 0.875rem/1.5 var(--mono);
  resize: vertical;
  transition: border-color var(--dur-fast) ease, background-color var(--dur-fast) ease;
}

.trial-form textarea:focus-visible {
  background: var(--surface);
  border-color: var(--accent);
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.running-status {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 10px 0 0;
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--accent-strong);
}

.running-dot {
  position: relative;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent);
}

.running-dot::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: var(--accent);
  animation: oj-pulse-ring 1.5s infinite;
}

.hint {
  margin: 0;
  font-size: 0.8125rem;
  color: var(--muted);
}

.case-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}

.case-badge.good {
  color: var(--easy);
  background: var(--easy-bg);
  border: 1px solid var(--easy-border);
}

.error,
.case-badge.error {
  color: var(--hard);
}

.case-badge.error {
  background: var(--hard-bg);
  border: 1px solid var(--hard-border);
}

.outcome {
  margin-top: 14px;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-inline-start: 3px solid var(--line-strong);
  border-radius: 10px;
  background: var(--surface);
}

.outcome--ok {
  border-inline-start-color: var(--easy);
}

.outcome--error {
  border-inline-start-color: var(--hard);
}

.outcome h3,
.outcome h4 {
  margin: 0 0 6px;
}

.outcome h3 {
  font-size: 0.92rem;
}

.outcome h4 {
  font-size: 0.8rem;
  color: var(--muted);
}

.values {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
  margin-top: 8px;
}

.values.with-expected {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.values section {
  min-width: 0;
}

.values .stderr {
  grid-column: 1 / -1;
}

.outcome pre {
  max-height: 160px;
  overflow: auto;
  margin: 0;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: var(--subtle);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-family: var(--mono);
  font-size: 0.84rem;
}

@media (max-width: 819px) {
  .practice-trial .oj-button,
  .trial-head select,
  .sample-reset {
    min-height: 42px;
  }
}

@media (max-width: 600px) {
  .values.with-expected {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
