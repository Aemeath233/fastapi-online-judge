<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { getTrialRun, startTrialRun, type TrialRunRequest, type TrialRunResult } from '@/api/trialRuns'
import { useRunPolling } from '@/composables/runPolling'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{ slug: string; language: string; source: string; sampleCount: number }>()
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const open = ref(false)
const mode = ref<TrialRunRequest['mode']>(props.sampleCount ? 'samples' : 'custom')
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

function show() {
  if (!auth.isAuthenticated) {
    void router.push({ name: 'login', query: { next: route.fullPath } })
    return
  }
  open.value = true
}

async function run() {
  if (working.value || !auth.isAuthenticated) return
  if (!props.source.trim()) {
    error.value = '请先在代码编辑器中填写代码。'
    return
  }
  if (mode.value === 'custom' && inputSize.value > 16384) return
  const ticket = generation
  const user = auth.user?.id
  const session = auth.sessionGeneration
  const slug = props.slug
  const current = () => ticket === generation && user === auth.user?.id &&
    session === auth.sessionGeneration && slug === props.slug
  const body = {
    language_key: props.language,
    source_code: props.source,
    mode: mode.value,
    custom_input: mode.value === 'custom' ? input.value : '',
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
    if (open.value) start()
  } catch (cause) {
    if (current()) error.value = cause instanceof ApiError ? cause.message : '无法开始试运行'
  } finally {
    if (current()) submitting.value = false
  }
}

watch(open, (visible) => {
  if (!visible) stop()
  else if (activeId.value && (!result.value || !finished(result.value))) start()
})

watch([() => props.slug, () => auth.user?.id, () => auth.sessionGeneration], () => {
  generation += 1
  stop()
  open.value = false
  input.value = ''
  activeId.value = ''
  submitting.value = false
  result.value = null
  error.value = ''
  pollFailed.value = false
  mode.value = props.sampleCount ? 'samples' : 'custom'
})

onBeforeUnmount(() => { generation += 1; dispose() })
</script>

<template>
  <el-button size="small" @click="show">试运行</el-button>
  <el-dialog v-model="open" title="试运行" width="min(760px, calc(100vw - 32px))" append-to-body>
    <form class="trial-form" @submit.prevent="run">
      <fieldset class="modes" :disabled="working">
        <legend class="sr-only">运行方式</legend>
        <label><input v-model="mode" type="radio" value="samples" :disabled="!sampleCount" /> 运行样例</label>
        <label><input v-model="mode" type="radio" value="custom" /> 自定义输入</label>
      </fieldset>
      <label v-if="mode === 'custom'" class="input-label">
        自定义输入
        <textarea v-model="input" rows="4" :disabled="working" placeholder="输入一段测试数据，也可以留空。" />
      </label>
      <p v-else class="hint">运行这道题的 {{ sampleCount }} 个公开样例。</p>
      <p v-if="mode === 'custom' && inputSize > 16384" class="error" role="alert">自定义输入最多 16 KiB。</p>
      <div class="trial-actions">
        <p class="hint">试运行使用当前代码，每个测试点最多运行 3 秒。</p>
        <button class="oj-button oj-button--primary" type="submit"
          :disabled="working || (mode === 'custom' && inputSize > 16384)">开始运行</button>
      </div>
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
        <div class="values">
          <section><h4>输入</h4><pre>{{ item.input || '（空）' }}</pre></section>
          <section v-if="item.expected !== null"><h4>预期输出</h4><pre>{{ item.expected || '（空）' }}</pre></section>
          <section><h4>实际输出</h4><pre>{{ item.stdout || '（空）' }}</pre></section>
          <section v-if="item.stderr" class="stderr"><h4>标准错误</h4><pre>{{ item.stderr }}</pre></section>
        </div>
      </article>
    </template>
  </el-dialog>
</template>

<style scoped>
.trial-form, .values { display: grid; gap: 12px; }
.trial-actions, .modes, .case-head { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; }
.trial-actions, .case-head { justify-content: space-between; }
.modes { border: 0; margin: 0; padding: 0; }
.modes label { cursor: pointer; }
.modes input { accent-color: var(--accent); }
.input-label { display: grid; gap: 5px; }
.input-label textarea {
  box-sizing: border-box; width: 100%; min-width: 0; padding: 8px;
  border: 1px solid var(--line); border-radius: 6px; background: var(--surface);
  color: var(--ink); font: inherit; font-family: var(--mono); resize: vertical;
}
.hint, .case-head span { margin: 0; font-size: .8125rem; color: var(--muted); }
.case-head .good { color: var(--accent); }
.error, .case-head .error { color: var(--danger); }
.outcome { margin-top: 15px; padding-top: 12px; border-top: 1px solid var(--line); }
.outcome h3, .outcome h4 { margin: 0 0 5px; }
.outcome h4 { font-size: .8125rem; }
.values { grid-template-columns: repeat(3, minmax(0, 1fr)); margin-top: 8px; }
.values section { min-width: 0; }
.values .stderr { grid-column: 1 / -1; }
.outcome pre {
  max-height: 160px; overflow: auto; margin: 0; padding: 8px; border-radius: 6px;
  background: var(--subtle); white-space: pre-wrap; overflow-wrap: anywhere; font-family: var(--mono);
}
.oj-button:disabled { opacity: .55; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
@media (max-width: 600px) { .values { grid-template-columns: minmax(0, 1fr); } }
</style>
