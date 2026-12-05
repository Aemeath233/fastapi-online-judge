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
  <section v-loading="loading" class="ops-view">
    <header class="head">
      <div>
        <h2>运维概览</h2>
        <p class="meta">
          生成时间：{{ formatTime(overview?.generated_at) }}
          <span class="divider">·</span>
          队列、SE 与沙箱健康
        </p>
      </div>
      <el-button @click="refreshAll">刷新</el-button>
    </header>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    />

    <template v-if="overview">
      <div class="cards">
        <div class="card">
          <span class="label">待判提交</span>
          <strong>{{ overview.queue.pending_runs }}</strong>
        </div>
        <div class="card">
          <span class="label">排队中</span>
          <strong>{{ overview.queue.queued_runs }}</strong>
        </div>
        <div class="card">
          <span class="label">评测中</span>
          <strong>{{ overview.queue.running_runs }}</strong>
        </div>
        <div class="card">
          <span class="label">重试中</span>
          <strong>{{ overview.queue.retrying_runs }}</strong>
        </div>
        <div class="card">
          <span class="label">未投递消息</span>
          <strong>{{ overview.queue.unpublished_outbox }}</strong>
        </div>
        <div class="card">
          <span class="label">未确认 SE</span>
          <strong>{{ overview.queue.unacknowledged_system_errors }}</strong>
        </div>
        <div class="card">
          <span class="label">最久排队</span>
          <strong>{{ formatWait(overview.queue.oldest_queued_seconds) }}</strong>
        </div>
        <div class="card">
          <span class="label">go-judge</span>
          <el-tag :type="overview.judge.status === 'ok' ? 'success' : 'danger'" size="small">
            {{ overview.judge.status === 'ok' ? overview.judge.version : '不可用' }}
          </el-tag>
          <span class="hint">
            {{ overview.judge.latency_ms ?? '—' }} ms
            {{ overview.judge.error ? `· ${overview.judge.error}` : '' }}
          </span>
        </div>
      </div>

      <section class="block">
        <h3>最近系统错误</h3>
        <el-table :data="overview.recent_system_errors" size="small" empty-text="暂无 SE">
          <el-table-column prop="run_id" label="Run" width="110" />
          <el-table-column prop="submission_id" label="提交" width="110" />
          <el-table-column prop="internal_error_code" label="错误码" />
          <el-table-column label="完成时间">
            <template #default="{ row }">{{ formatTime(row.finished_at) }}</template>
          </el-table-column>
        </el-table>
      </section>
    </template>

    <section class="block">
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
        <el-button type="primary" :loading="batchSubmitting" :disabled="batchSubmitting" @click="submitBatch">
          提批重判
        </el-button>
        <span v-if="batchError" class="error">{{ batchError }}</span>
      </div>
      <el-table v-if="batchResult" :data="batchResult.items" size="small" class="result">
        <el-table-column prop="submission_id" label="提交" width="110" />
        <el-table-column prop="status" label="结果" width="100" />
        <el-table-column prop="generation" label="Generation" width="110" />
        <el-table-column prop="error_code" label="错误码" />
        <el-table-column prop="error_message" label="说明" />
      </el-table>
    </section>

    <section class="block">
      <h3>榜单重建</h3>
      <div class="actions">
        <el-button :loading="rebuildLoading" :disabled="rebuildLoading" @click="onRebuildPractice">重建练习榜</el-button>
        <el-input v-model="contestId" class="contest-input" placeholder="比赛编号" />
        <el-button :loading="rebuildLoading" :disabled="rebuildLoading" @click="onRebuildContest">重建比赛榜</el-button>
      </div>
      <p v-if="rebuildMessage" class="hint">{{ rebuildMessage }}</p>
    </section>

    <section class="block">
      <h3>审计日志</h3>
      <el-table v-loading="auditLoading" :data="auditItems" size="small" empty-text="暂无记录">
        <el-table-column prop="created_at" label="时间" width="180">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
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
  margin: 0 0 8px;
}
.meta {
  margin: 0;
  font-size: 13px;
  color: #4e5969;
}
.divider {
  margin: 0 6px;
}
.state {
  margin: 12px 0;
}
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
  gap: 12px;
  margin-top: 16px;
}
.card {
  background: #fff;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.label {
  font-size: 13px;
  color: #86909c;
}
.card strong {
  font-size: 22px;
  color: #1d2129;
}
.block {
  margin-top: 20px;
  background: #fff;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  padding: 16px 20px;
}
.block h3 {
  margin: 0 0 12px;
  font-size: 16px;
}
.hint {
  margin: 6px 0;
  font-size: 13px;
  color: #86909c;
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
  color: #f53f3f;
  font-size: 13px;
}
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
