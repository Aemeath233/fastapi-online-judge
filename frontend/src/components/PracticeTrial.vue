<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, useId, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { getTrialRun, startTrialRun, type TrialRunRequest, type TrialRunResult } from '@/api/trialRuns'
import { useRunPolling } from '@/composables/runPolling'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{ slug: string; language: string; source: string; sampleCount: number }>()
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const id = useId()
const customOpen = ref(!props.sampleCount)
const input = ref('')
const activeId = ref('')
const submitting = ref(false)
const result = shallowRef<TrialRunResult | null>(null)
const error = ref('')
const pollFailed = ref(false)
let generation = 0

const labels = {
  MATCH: '与预期一致', MISMATCH: '与预期不一致', OK: '运行完成',
  RE: '运行错误', TLE: '运行超时', MLE: '内存超限', OLE: '输出超限',
}
const inputSize = computed(() => new TextEncoder().encode(input.value).length)

function finished(value: TrialRunResult): boolean {
  return value.state !== 'QUEUED' && value.state !== 'RUNNING'
}

const { start, stop, dispose, polling } = useRunPolling<TrialRunResult>({
  fetcher: () => getTrialRun(activeId.value),
  isTerminal: finished,
  fastMs: 900,
  onData: (value) => {
    if (value.id !== activeId.value) return
    result.value = value
    error.value = ''
    pollFailed.value = false
  },
  onError: (cause) => {
    stop()
    if (cause instanceof ApiError && (cause.status === 401 || cause.status === 404)) {
      activeId.value = ''
    } else {
      pollFailed.value = true
    }
    error.value = cause instanceof ApiError ? cause.message : '暂时无法获取运行结果'
  },
})

const working = computed(() => submitting.value || polling.value)

function retryResult() {
  if (!working.value && activeId.value && pollFailed.value) start()
}

async function run(mode: TrialRunRequest['mode']) {
  if (working.value || (mode === 'samples' && !props.sampleCount)) return
  if (!auth.isAuthenticated) {
    void router.push({ name: 'login', query: { next: route.fullPath } })
    return
  }
  if (!props.source.trim()) {
    error.value = '请先在代码编辑器中填写代码。'
    return
  }
  if (mode === 'custom' && inputSize.value > 16384) return
  const ticket = generation
  const user = auth.user?.id
  const session = auth.sessionGeneration
  const slug = props.slug
  const current = () => ticket === generation && user === auth.user?.id &&
    session === auth.sessionGeneration && slug === props.slug
  const body: TrialRunRequest = {
    language_key: props.language,
    source_code: props.source,
    mode,
    custom_input: mode === 'custom' ? input.value : '',
  }
  submitting.value = true
  activeId.value = ''
  result.value = null
  error.value = ''
  pollFailed.value = false
  try {
    const accepted = await auth.write((csrf) => current()
      ? startTrialRun(slug, body, csrf, { notifyUnauthorized: current })
      : Promise.resolve(null))
    if (!current() || !accepted) return
    activeId.value = accepted.id
    start()
  } catch (cause) {
    if (current()) error.value = cause instanceof ApiError ? cause.message : '无法开始试运行'
  } finally {
    if (current()) submitting.value = false
  }
}

watch([() => props.slug, () => auth.user?.id, () => auth.sessionGeneration], () => {
  generation += 1
  stop()
  customOpen.value = !props.sampleCount
  input.value = ''
  activeId.value = ''
  submitting.value = false
  result.value = null
  error.value = ''
  pollFailed.value = false
})

onBeforeUnmount(() => { generation += 1; dispose() })
</script>

<template>
  <section class="practice-trial" :aria-labelledby="`${id}-title`">
    <header class="trial-head">
      <h2 :id="`${id}-title`">试运行</h2>
      <div class="trial-actions">
        <button
          v-if="sampleCount"
          class="oj-button run-button"
          type="button"
          :disabled="working"
          @click="run('samples')"
        >运行样例</button>
        <button
          class="oj-button custom-toggle"
          type="button"
          :aria-expanded="customOpen"
          :aria-controls="`${id}-custom`"
          @click="customOpen = !customOpen"
        >自定义输入</button>
      </div>
    </header>
    <form v-show="customOpen" :id="`${id}-custom`" class="trial-form" @submit.prevent="run('custom')">
      <label :for="`${id}-input`">输入数据</label>
      <textarea :id="`${id}-input`" v-model="input" rows="3" placeholder="可以留空" />
      <p v-if="inputSize > 16384" class="error" role="alert">自定义输入最多 16 KiB。</p>
      <button class="oj-button run-button" type="submit" :disabled="working || inputSize > 16384">
        运行自定义输入
      </button>
    </form>
    <p v-if="working" role="status">{{ result?.state === 'RUNNING' ? '代码运行中…' : '等待运行…' }}</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <button v-if="pollFailed && activeId && !working" class="oj-button" type="button" @click="retryResult">重试获取结果</button>
    <template v-if="result">
      <p v-if="result.state === 'FAILED'" class="error" role="alert">{{ result.message ?? '运行失败' }}</p>
      <section v-if="result.state === 'COMPILE_ERROR'" class="outcome">
        <h3>编译失败</h3>
        <pre>{{ result.compile_output || '编译没有返回诊断信息。' }}</pre>
      </section>
      <article v-for="item in result.cases" :key="item.ordinal" class="outcome">
        <header class="case-head">
          <h3>{{ result.mode === 'samples' ? `样例 ${item.ordinal}` : '自定义测试' }}</h3>
          <span :class="item.status === 'MATCH' || item.status === 'OK' ? 'good' : 'error'">
            {{ labels[item.status] }} · {{ item.time_ms }} ms
          </span>
        </header>
        <p v-if="item.truncated" class="hint">内容较长，部分文本已省略。</p>
        <div class="values" :class="{ 'custom-values': result.mode === 'custom' }">
          <section><h4>输入</h4><pre>{{ item.input || '（空）' }}</pre></section>
          <section v-if="item.expected !== null"><h4>预期输出</h4><pre>{{ item.expected || '（空）' }}</pre></section>
          <section><h4>实际输出</h4><pre>{{ item.stdout || '（空）' }}</pre></section>
          <section v-if="item.stderr" class="stderr"><h4>标准错误</h4><pre>{{ item.stderr }}</pre></section>
        </div>
      </article>
    </template>
  </section>
</template>

<style scoped>
.practice-trial {
  padding: 12px 14px;
  border-top: 1px solid var(--line);
  overflow-wrap: anywhere;
}

.trial-head, .trial-actions, .case-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.trial-head, .case-head { justify-content: space-between; }
.trial-head h2 { margin: 0; font-size: 1rem; }
.trial-actions { gap: 6px; }
.practice-trial .oj-button { min-height: 38px; padding: 6px 11px; cursor: pointer; }
.run-button, .custom-toggle[aria-expanded='true'] { background: var(--accent-soft); color: var(--accent-strong); }
.practice-trial .oj-button:disabled { opacity: .55; cursor: not-allowed; }

.trial-form { display: grid; gap: 6px; margin-top: 12px; }
.trial-form label { color: var(--muted); font-size: .8125rem; }
.trial-form button { justify-self: end; }
.trial-form textarea {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  padding: 8px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--surface);
  color: var(--ink);
  font: .875rem/1.5 var(--mono);
  resize: vertical;
}

.trial-form textarea:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.hint, .case-head span { margin: 0; font-size: .8125rem; color: var(--muted); }
.case-head .good { color: var(--accent); }
.error, .case-head .error { color: var(--danger); }
.outcome { margin-top: 15px; padding-top: 12px; border-top: 1px solid var(--line); }
.outcome h3, .outcome h4 { margin: 0 0 5px; }
.outcome h4 { font-size: .8125rem; }
.values {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  margin-top: 8px;
}
.values.custom-values { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.values section { min-width: 0; }
.values .stderr { grid-column: 1 / -1; }
.outcome pre {
  max-height: 160px; overflow: auto; margin: 0; padding: 8px; border-radius: 6px;
  background: var(--subtle); white-space: pre-wrap; overflow-wrap: anywhere; font-family: var(--mono);
}
@media (max-width: 819px) {
  .practice-trial .oj-button { min-height: 42px; }
}

@media (max-width: 600px) {
  .values, .values.custom-values { grid-template-columns: minmax(0, 1fr); }
}
</style>
