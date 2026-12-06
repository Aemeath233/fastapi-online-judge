<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

import {
  createRejudgeBatch,
  getAdminOverview,
  listAuditLogs,
  rebuildContest,
  rebuildPractice,
  type AdminOverview,
  type AuditLogItem,
  type BatchRejudgeResponse,
} from '@/api/adminOps'
import { ApiError } from '@/api/http'
import AnimatedNumber from '@/components/AnimatedNumber.vue'
import OjIcon from '@/components/OjIcon.vue'
import { IdempotentSubmitter } from '@/composables/submission'
import { useLatestRead } from '@/composables/latestRead'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const overviewRead = useLatestRead()
const auditRead = useLatestRead()

const loading = ref(false)
const errorMessage = ref('')
const overview = ref<AdminOverview | null>(null)
const auditItems = ref<AuditLogItem[]>([])
const auditTotal = ref(0)
const auditPage = ref(1)
const auditPageSize = 10
const auditLoading = ref(false)

const batchIds = ref('')
const batchReason = ref('')
const batchSubmitting = ref(false)
const batchError = ref('')
const batchResult = ref<BatchRejudgeResponse | null>(null)
const batchSubmitter = new IdempotentSubmitter()
let pageActive = true
watch([() => store.sessionGeneration, () => store.user?.id], () => {
  overviewRead.cancel()
  auditRead.cancel()
  overview.value = null
  auditItems.value = []
  auditTotal.value = 0
  auditPage.value = 1
  if (store.isAdmin) void refreshAll()
  batchSubmitter.reset()
  batchSubmitting.value = false
  batchResult.value = null
})
onBeforeUnmount(() => { pageActive = false })

const contestId = ref('')
const rebuildLoading = ref(false)
const rebuildMessage = ref('')

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function formatWait(seconds: number | null): string {
  if (seconds === null) return '—'
  if (seconds < 60) return `${seconds}s`
  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`
}

async function loadOverview(): Promise<void> {
  const generation = store.sessionGeneration
  const { current, options } = overviewRead.begin(() => generation === store.sessionGeneration)
  loading.value = true
  errorMessage.value = ''
  try {
    const next = await getAdminOverview(options)
    if (current()) overview.value = next
  } catch (error) {
    if (!current()) return
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (current()) loading.value = false
  }
}

async function loadAudit(): Promise<void> {
  const generation = store.sessionGeneration
  const { current, options } = auditRead.begin(() => generation === store.sessionGeneration)
  auditLoading.value = true
  try {
    const data = await listAuditLogs({ page: auditPage.value, page_size: auditPageSize }, options)
    if (!current()) return
    auditItems.value = data.items
    auditTotal.value = data.total
  } catch (error) {
    if (current()) errorMessage.value = error instanceof ApiError ? error.message : '审计日志加载失败'
  } finally {
    if (current()) auditLoading.value = false
  }
}

async function refreshAll(): Promise<void> {
  await Promise.all([loadOverview(), loadAudit()])
}

function parseIds(): string[] {
  return batchIds.value
    .split(/[\s,，]+/)
    .map((value) => value.trim())
    .filter(Boolean)
}

async function submitBatch(): Promise<void> {
  if (batchSubmitting.value) return
  const ids = parseIds()
  batchError.value = ''
  batchResult.value = null
  if (ids.length === 0) {
    batchError.value = '请输入至少一个提交编号'
    return
  }
  const reason = batchReason.value.trim() || null
  const session = store.sessionGeneration
  const actor = store.user?.id
  const current = () => pageActive && store.sessionGeneration === session && store.user?.id === actor
  const key = batchSubmitter.keyFor({ ids, reason })
  batchSubmitting.value = true
  try {
    const result = await store.write((csrf) => current()
      ? createRejudgeBatch(ids, reason, csrf, key) : Promise.resolve(null),
    )
    if (!result || !current()) return
    batchResult.value = result
    batchSubmitter.reset()
    ElMessage.success(`批量重判完成：成功 ${batchResult.value.succeeded}，失败 ${batchResult.value.failed}`)
    await loadOverview()
  } catch (error) {
    if (!current()) return
    batchError.value = error instanceof ApiError && error.status >= 400 && error.status < 500
      ? error.message : '未收到批次结果。可以用相同内容重试，系统会核对原批次。'
  } finally {
    if (current()) batchSubmitting.value = false
  }
}

async function onRebuildPractice(): Promise<void> {
  if (rebuildLoading.value) return
  rebuildLoading.value = true
  rebuildMessage.value = ''
  try {
    const result = await store.write((csrf) => rebuildPractice(csrf))
    rebuildMessage.value = `练习榜已重建：${result.entries} 条`
    ElMessage.success(rebuildMessage.value)
  } catch (error) {
    rebuildMessage.value = error instanceof ApiError ? error.message : '重建失败'
  } finally {
    rebuildLoading.value = false
  }
}

async function onRebuildContest(): Promise<void> {
  if (rebuildLoading.value) return
  const id = contestId.value.trim()
  if (!id) {
    rebuildMessage.value = '请输入比赛编号'
    return
  }
  rebuildLoading.value = true
  rebuildMessage.value = ''
  try {
    const result = await store.write((csrf) => rebuildContest(id, csrf))
    rebuildMessage.value = `比赛 ${result.contest_id} 榜单已重建：${result.entries} 条`
    ElMessage.success(rebuildMessage.value)
  } catch (error) {
    rebuildMessage.value = error instanceof ApiError ? error.message : '重建失败'
  } finally {
    rebuildLoading.value = false
  }
}

function onAuditPage(page: number): void {
  auditPage.value = page
  void loadAudit()
}

onMounted(() => {
  void refreshAll()
})
</script>

<template>
  <section v-loading="loading" class="ops-view oj-fade-up">
    <header class="head">
      <div>
        <h2><OjIcon name="sliders" :size="20" />运维概览</h2>
        <p class="meta">
          生成时间：<span class="tabular-time">{{ formatTime(overview?.generated_at) }}</span>
          <span class="divider">·</span>
          队列、SE 与沙箱健康
        </p>
      </div>
      <el-button class="oj-pressable" @click="refreshAll"><OjIcon name="rotate" :size="14" />刷新</el-button>
    </header>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    />

    <template v-if="overview">
      <div class="cards oj-stagger">
        <div class="card oj-card-interactive">
          <span class="label">待判提交</span>
          <strong class="metric"><AnimatedNumber :value="overview.queue.pending_runs" /></strong>
        </div>
        <div class="card oj-card-interactive">
          <span class="label">排队中</span>
          <strong class="metric"><AnimatedNumber :value="overview.queue.queued_runs" /></strong>
        </div>
        <div class="card oj-card-interactive">
          <span class="label">评测中</span>
          <strong class="metric"><AnimatedNumber :value="overview.queue.running_runs" /></strong>
        </div>
        <div class="card oj-card-interactive" :class="{ 'card--warn': overview.queue.retrying_runs > 0 }">
          <span class="label">重试中</span>
          <strong class="metric"><AnimatedNumber :value="overview.queue.retrying_runs" /></strong>
        </div>
        <div class="card oj-card-interactive">
          <span class="label">未投递消息</span>
          <strong class="metric"><AnimatedNumber :value="overview.queue.unpublished_outbox" /></strong>
        </div>
        <div class="card oj-card-interactive" :class="{ 'card--danger': overview.queue.unacknowledged_system_errors > 0 }">
          <span class="label">未确认 SE</span>
          <strong class="metric"><AnimatedNumber :value="overview.queue.unacknowledged_system_errors" /></strong>
        </div>
        <div class="card oj-card-interactive">
          <span class="label">最久排队</span>
          <strong class="metric">{{ formatWait(overview.queue.oldest_queued_seconds) }}</strong>
        </div>
        <div class="card oj-card-interactive" :class="overview.judge.status === 'ok' ? 'card--ok' : 'card--danger'">
          <span class="label">go-judge</span>
          <div class="judge-pill" :class="overview.judge.status === 'ok' ? 'judge-pill--ok' : 'judge-pill--down'">
            <span class="health-dot" :class="{ 'oj-pulse-ring': overview.judge.status === 'ok' }" aria-hidden="true" />
            <span>{{ overview.judge.status === 'ok' ? overview.judge.version : '不可用' }}</span>
          </div>
          <span class="hint tabular-time">
            {{ overview.judge.latency_ms ?? '—' }} ms
            {{ overview.judge.error ? `· ${overview.judge.error}` : '' }}
          </span>
        </div>
      </div>

      <section class="block oj-fade-up">
        <h3>最近系统错误</h3>
        <el-table :data="overview.recent_system_errors" size="small" class="oj-table" empty-text="暂无 SE">
          <el-table-column prop="run_id" label="Run" width="110" />
          <el-table-column prop="submission_id" label="提交" width="110" />
          <el-table-column prop="internal_error_code" label="错误码" />
          <el-table-column label="完成时间">
            <template #default="{ row }"><span class="tabular-time">{{ formatTime(row.finished_at) }}</span></template>
          </el-table-column>
        </el-table>
      </section>
    </template>

    <section class="block oj-fade-up">
      <h3>受限批量重判</h3>
      <p class="hint">
        每行或逗号分隔提交编号，单次上限由服务端配置。失败项逐条返回，成功项创建新 generation。
      </p>
      <el-input
        v-model="batchIds"
        type="textarea"
        :rows="3"
        placeholder="例如：101, 102, 103"
      />
      <el-input v-model="batchReason" class="reason" maxlength="200" placeholder="原因（可选，1–200 字）" />
      <div class="actions">
        <el-button type="primary" class="oj-pressable" :loading="batchSubmitting" :disabled="batchSubmitting" @click="submitBatch">
          提批重判
        </el-button>
        <span v-if="batchError" class="error">{{ batchError }}</span>
      </div>
      <el-table v-if="batchResult" :data="batchResult.items" size="small" class="result oj-table">
        <el-table-column prop="submission_id" label="提交" width="110" />
        <el-table-column prop="status" label="结果" width="100" />
        <el-table-column prop="generation" label="Generation" width="110" />
        <el-table-column prop="error_code" label="错误码" />
        <el-table-column prop="error_message" label="说明" />
      </el-table>
    </section>

    <section class="block oj-fade-up">
      <h3>榜单重建</h3>
      <div class="actions">
        <el-button class="oj-pressable" :loading="rebuildLoading" :disabled="rebuildLoading" @click="onRebuildPractice">重建练习榜</el-button>
        <el-input v-model="contestId" class="contest-input" placeholder="比赛编号" />
        <el-button class="oj-pressable" :loading="rebuildLoading" :disabled="rebuildLoading" @click="onRebuildContest">重建比赛榜</el-button>
      </div>
      <p v-if="rebuildMessage" class="hint">{{ rebuildMessage }}</p>
    </section>

    <section class="block oj-fade-up">
      <h3>审计日志</h3>
      <el-table v-loading="auditLoading" :data="auditItems" size="small" class="oj-table" empty-text="暂无记录">
        <el-table-column prop="created_at" label="时间" width="180">
          <template #default="{ row }"><span class="tabular-time">{{ formatTime(row.created_at) }}</span></template>
        </el-table-column>
        <el-table-column prop="actor_username" label="操作者" width="110" />
        <el-table-column prop="action" label="动作" width="180" />
        <el-table-column prop="object_type" label="对象" width="120" />
        <el-table-column prop="object_id" label="对象 ID" width="120" />
        <el-table-column prop="summary" label="摘要" />
        <el-table-column prop="reason" label="原因" width="160" />
      </el-table>
      <el-pagination
        class="pager"
        layout="prev, pager, next"
        :total="auditTotal"
        :page-size="auditPageSize"
        :current-page="auditPage"
        @current-change="onAuditPage"
      />
    </section>
  </section>
</template>

<style scoped>
.ops-view {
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
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 6px;
}
.head :deep(.el-button > span) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.meta {
  margin: 0;
  font-size: 13px;
  color: var(--muted);
}
.tabular-time {
  font-variant-numeric: tabular-nums;
}
.divider {
  margin: 0 6px;
}
.state {
  margin: 12px 0;
}
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(176px, 1fr));
  gap: 12px;
  margin-top: 16px;
}
.card {
  background: var(--surface);
  border: 1px solid var(--line);
  border-top: 3px solid var(--line);
  border-radius: var(--radius);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  box-shadow: var(--shadow-xs);
}
.card--warn {
  border-top-color: var(--warn);
  background: color-mix(in srgb, var(--warn-soft) 45%, var(--surface));
}
.card--danger {
  border-top-color: var(--danger);
  background: color-mix(in srgb, var(--danger-soft) 45%, var(--surface));
}
.card--ok {
  border-top-color: var(--easy);
}
.label {
  font-size: 12.5px;
  color: var(--muted);
  font-weight: 500;
}
.metric {
  font-size: 24px;
  line-height: 1.2;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}
.judge-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  width: fit-content;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}
.judge-pill--ok {
  background: var(--easy-soft);
  color: var(--easy);
}
.judge-pill--down {
  background: var(--danger-soft);
  color: var(--danger);
}
.health-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
}
.block {
  margin-top: 18px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 18px 20px;
  box-shadow: var(--shadow-xs);
}
.block h3 {
  margin: 0 0 12px;
  font-size: 16px;
}
.hint {
  margin: 6px 0;
  font-size: 13px;
  color: var(--muted);
}
.reason {
  margin-top: 8px;
}
.actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
  flex-wrap: wrap;
}
.contest-input {
  width: 160px;
}
.result {
  margin-top: 12px;
}
.error {
  color: var(--danger);
  font-size: 13px;
}
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
