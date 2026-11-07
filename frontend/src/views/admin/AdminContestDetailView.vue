<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  CONTEST_PHASE_LABELS,
  CONTEST_STATUS_LABELS,
  adminCancelContest,
  adminGetContest,
  adminPublishContest,
  adminUpdateContest,
  formatPenaltySeconds,
  fromDateTimeLocal,
  toDateTimeLocal,
  type AdminContestDetail,
  type ContestPhase,
  type ContestStatus,
  type ContestUpdateRequest,
} from '@/api/contests'
import { ApiError } from '@/api/http'
import { LANGUAGE_LABELS } from '@/api/problems'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const store = useAuthStore()

const contestId = computed(() => String(route.params.id ?? ''))

const loading = ref(false)
const errorMessage = ref('')
const actionError = ref('')
const contest = ref<AdminContestDetail | null>(null)
const saving = ref(false)
const publishing = ref(false)
const cancelling = ref(false)

interface ProblemRow {
  problem_id: string
  version_id: string
  label: string
}

const form = reactive<{
  title: string
  description_md: string
  startAt: string
  endAt: string
  registrationOpenAt: string
  registrationCloseAt: string
  penaltySeconds: number
  allowedLanguages: string[]
  problems: ProblemRow[]
}>({
  title: '',
  description_md: '',
  startAt: '',
  endAt: '',
  registrationOpenAt: '',
  registrationCloseAt: '',
  penaltySeconds: 1200,
  allowedLanguages: [],
  problems: [],
})

const editable = computed(() => {
  if (!contest.value) return false
  return contest.value.status !== 'cancelled' && contest.value.phase === 'upcoming'
})

const canPublish = computed(
  () => contest.value?.status === 'draft' && contest.value?.phase !== 'ended',
)

const canCancel = computed(() => contest.value?.status !== 'cancelled')

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function describeError(error: unknown): string {
  if (!(error instanceof ApiError)) return '网络错误，请稍后重试'
  const details = error.details as
    | {
        fields?: { field: string; message: string }[]
        errors?: { code?: string; message: string; path?: string | null }[]
      }
    | null
  const parts: string[] = []
  for (const item of details?.fields ?? []) parts.push(`${item.field}：${item.message}`)
  for (const item of details?.errors ?? []) {
    parts.push(
      `${item.path ? `${item.path}：` : ''}${item.code ? `${item.code} ` : ''}${item.message}`,
    )
  }
  return parts.length ? `${error.message}（${parts.join('；')}）` : error.message
}

function fill(detail: AdminContestDetail): void {
  contest.value = detail
  form.title = detail.title
  form.description_md = detail.description_md
  form.startAt = toDateTimeLocal(detail.start_at)
  form.endAt = toDateTimeLocal(detail.end_at)
  form.registrationOpenAt = toDateTimeLocal(detail.registration_open_at)
  form.registrationCloseAt = toDateTimeLocal(detail.registration_close_at)
  form.penaltySeconds = detail.penalty_seconds
  form.allowedLanguages = [...detail.allowed_languages]
  form.problems = detail.problems.map((item) => ({
    problem_id: String(item.problem_id),
    version_id: String(item.version_id),
    label: item.label,
  }))
}

async function load(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  actionError.value = ''
  try {
    fill(await adminGetContest(contestId.value))
  } catch (error) {
    errorMessage.value = describeError(error)
  } finally {
    loading.value = false
  }
}

function nextLabel(): string {
  const used = new Set(form.problems.map((row) => row.label.trim()).filter(Boolean))
  for (const char of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') {
    if (!used.has(char)) return char
  }
  return String(form.problems.length + 1)
}

function addProblemRow(): void {
  if (form.problems.length >= 30) return
  form.problems.push({ problem_id: '', version_id: '', label: nextLabel() })
}

function removeProblemRow(index: number): void {
  if (form.problems.length <= 1) return
  form.problems.splice(index, 1)
}

function validate(): string | null {
  if (!form.title.trim()) return '标题不能为空'
  const startAt = fromDateTimeLocal(form.startAt)
  const endAt = fromDateTimeLocal(form.endAt)
  const registrationOpenAt = fromDateTimeLocal(form.registrationOpenAt)
  if (!startAt || !endAt || !registrationOpenAt) return '时间格式不正确'
  if (new Date(startAt) >= new Date(endAt)) return '结束时间必须晚于开始时间'
  if (form.registrationCloseAt) {
    const closeAt = fromDateTimeLocal(form.registrationCloseAt)
    if (!closeAt) return '报名截止时间格式不正确'
    if (new Date(registrationOpenAt) > new Date(closeAt)) {
      return '报名截止时间不能早于报名开始时间'
    }
  }
  if (form.penaltySeconds < 0 || form.penaltySeconds > 7200) {
    return '罚时须在 0–7200 秒之间'
  }
  if (form.allowedLanguages.length === 0) return '至少选择一种语言'
  if (form.problems.length === 0) return '至少绑定一道题目'
  const labels = new Set<string>()
  for (const row of form.problems) {
    if (!/^\d+$/.test(row.problem_id.trim()) || Number(row.problem_id) <= 0) {
      return '题目 ID 必须为正整数'
    }
    if (!/^\d+$/.test(row.version_id.trim()) || Number(row.version_id) <= 0) {
      return '版本 ID 必须为正整数'
    }
    const label = row.label.trim()
    if (!/^[A-Z0-9]{1,8}$/.test(label)) return '题目标号须为 1–8 位大写字母或数字'
    if (labels.has(label)) return `题目标号 ${label} 重复`
    labels.add(label)
  }
  return null
}

async function save(): Promise<void> {
  actionError.value = ''
  const message = validate()
  if (message) {
    actionError.value = message
    return
  }
  const startAt = fromDateTimeLocal(form.startAt)
  const endAt = fromDateTimeLocal(form.endAt)
  const registrationOpenAt = fromDateTimeLocal(form.registrationOpenAt)
  if (!startAt || !endAt || !registrationOpenAt) {
    actionError.value = '时间格式不正确'
    return
  }
  const body: ContestUpdateRequest = {
    title: form.title.trim(),
    description_md: form.description_md,
    start_at: startAt,
    end_at: endAt,
    registration_open_at: registrationOpenAt,
    registration_close_at: fromDateTimeLocal(form.registrationCloseAt),
    penalty_seconds: form.penaltySeconds,
    allowed_languages: [...form.allowedLanguages],
    problems: form.problems.map((row) => ({
      problem_id: Number(row.problem_id),
      version_id: Number(row.version_id),
      label: row.label.trim(),
    })),
  }
  saving.value = true
  try {
    const updated = await store.write((csrf) =>
      adminUpdateContest(contestId.value, body, csrf),
    )
    fill(updated)
    ElMessage.success('比赛配置已保存')
  } catch (error) {
    actionError.value = describeError(error)
  } finally {
    saving.value = false
  }
}

async function publish(): Promise<void> {
  actionError.value = ''
  publishing.value = true
  try {
    const updated = await store.write((csrf) =>
      adminPublishContest(contestId.value, csrf),
    )
    fill(updated)
    ElMessage.success('比赛已发布')
  } catch (error) {
    actionError.value = describeError(error)
  } finally {
    publishing.value = false
  }
}

async function cancel(): Promise<void> {
  try {
    await ElMessageBox.confirm(
      '取消后比赛将从公开列表隐藏，题面、提交与榜单全部拒绝写入，确认继续？',
      '取消比赛',
      { type: 'warning', confirmButtonText: '取消比赛', cancelButtonText: '返回' },
    )
  } catch {
    return
  }
  actionError.value = ''
  cancelling.value = true
  try {
    const updated = await store.write((csrf) =>
      adminCancelContest(contestId.value, csrf),
    )
    fill(updated)
    ElMessage.success('比赛已取消')
  } catch (error) {
    actionError.value = describeError(error)
  } finally {
    cancelling.value = false
  }
}

watch(
  () => route.params.id,
  (id) => {
    if (typeof id === 'string' && id) void load()
  },
  { immediate: true },
)
</script>

<template>
  <section v-loading="loading" class="admin-contest-detail">
    <div class="back-links">
      <el-button size="small" @click="router.push('/admin/contests')">返回比赛管理</el-button>
      <el-button
        v-if="contest"
        size="small"
        @click="router.push(`/contests/${contest.id}`)"
      >
        公开详情
      </el-button>
    </div>

    <el-alert v-if="errorMessage" type="error" :closable="false" :title="errorMessage" class="state">
      <el-button size="small" @click="load">重试</el-button>
    </el-alert>

    <template v-else-if="contest">
      <header class="head">
        <div>
          <h2>
            {{ contest.title }}
            <el-tag
              size="small"
              class="status"
              :type="contest.status === 'published' ? 'success' : contest.status === 'cancelled' ? 'danger' : 'info'"
            >
              {{ CONTEST_STATUS_LABELS[contest.status as ContestStatus] }}
            </el-tag>
            <el-tag size="small" type="warning" effect="plain">
              {{ CONTEST_PHASE_LABELS[contest.phase as ContestPhase] }}
            </el-tag>
          </h2>
          <p class="sub">
            ID：{{ contest.id }} · 题数：{{ contest.problem_count }} · 罚时：
            {{ formatPenaltySeconds(contest.penalty_seconds) }}
          </p>
        </div>
        <div class="actions">
          <el-button
            v-if="canPublish"
            type="success"
            :loading="publishing"
            @click="publish"
          >
            发布
          </el-button>
          <el-button
            v-if="canCancel && contest.status !== 'cancelled'"
            type="danger"
            plain
            :loading="cancelling"
            @click="cancel"
          >
            取消比赛
          </el-button>
        </div>
      </header>

      <el-alert
        v-if="actionError"
        type="error"
        :closable="false"
        :title="actionError"
        class="state"
      />
      <el-alert
        v-if="!editable"
        type="info"
        :closable="false"
        class="state"
        :title="contest.status === 'cancelled' ? '比赛已取消，配置只读。' : '比赛已开始，配置只读。'"
      />

      <el-descriptions :column="3" border class="summary">
        <el-descriptions-item label="开始时间">{{ formatTime(contest.start_at) }}</el-descriptions-item>
        <el-descriptions-item label="结束时间">{{ formatTime(contest.end_at) }}</el-descriptions-item>
        <el-descriptions-item label="报名窗口">
          {{ formatTime(contest.registration_open_at) }} 至
          {{ formatTime(contest.registration_close_at) }}
        </el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ formatTime(contest.created_at) }}</el-descriptions-item>
        <el-descriptions-item label="发布时间">{{ formatTime(contest.published_at) }}</el-descriptions-item>
        <el-descriptions-item label="支持语言">
          <el-tag
            v-for="lang in contest.allowed_languages"
            :key="lang"
            size="small"
            effect="plain"
            class="lang-tag"
          >
            {{ LANGUAGE_LABELS[lang] ?? lang }}
          </el-tag>
        </el-descriptions-item>
      </el-descriptions>

      <el-card class="block" shadow="never">
        <template #header><strong>基本配置</strong></template>
        <el-form label-width="120px" :disabled="!editable" @submit.prevent>
          <el-form-item label="标题">
            <el-input v-model="form.title" maxlength="120" />
          </el-form-item>
          <el-form-item label="比赛说明">
            <el-input v-model="form.description_md" type="textarea" :rows="4" />
          </el-form-item>
          <div class="grid">
            <el-form-item label="开始时间">
              <el-input v-model="form.startAt" type="datetime-local" />
            </el-form-item>
            <el-form-item label="结束时间">
              <el-input v-model="form.endAt" type="datetime-local" />
            </el-form-item>
            <el-form-item label="报名开始">
              <el-input v-model="form.registrationOpenAt" type="datetime-local" />
            </el-form-item>
            <el-form-item label="报名截止">
              <el-input v-model="form.registrationCloseAt" type="datetime-local" />
            </el-form-item>
          </div>
          <p class="hint">按本地时区展示与填写，提交时转换为 UTC ISO。</p>
          <el-form-item label="罚时（秒）">
            <el-input-number v-model="form.penaltySeconds" :min="0" :max="7200" :step="60" />
          </el-form-item>
          <el-form-item label="允许语言">
            <el-checkbox-group v-model="form.allowedLanguages">
              <el-checkbox v-for="(label, key) in LANGUAGE_LABELS" :key="key" :value="key">
                {{ label }}
              </el-checkbox>
            </el-checkbox-group>
          </el-form-item>
          <el-form-item v-if="editable">
            <el-button type="primary" :loading="saving" @click="save">保存配置</el-button>
          </el-form-item>
        </el-form>
      </el-card>

      <el-card class="block" shadow="never">
        <template #header><strong>当前题目绑定</strong></template>
        <el-table :data="contest.problems" size="small" empty-text="未绑定题目">
          <el-table-column prop="label" label="标号" width="80" />
          <el-table-column prop="ordinal" label="序" width="60" />
          <el-table-column prop="problem_slug" label="题目编号" min-width="140" />
          <el-table-column prop="problem_title" label="标题" min-width="180" />
          <el-table-column prop="version_no" label="版本" width="80" />
          <el-table-column prop="problem_id" label="题目 ID" width="100" />
          <el-table-column prop="version_id" label="版本 ID" width="100" />
        </el-table>
      </el-card>

      <el-card v-if="editable" class="block" shadow="never">
        <template #header><strong>编辑题目绑定</strong></template>
        <div class="bindings">
          <div v-for="(row, index) in form.problems" :key="index" class="binding-row">
            <el-input v-model="row.problem_id" placeholder="题目 ID" class="binding-input" />
            <el-input v-model="row.version_id" placeholder="版本 ID" class="binding-input" />
            <el-input v-model="row.label" placeholder="标号" class="binding-label" maxlength="8" />
            <el-button
              size="small"
              type="danger"
              plain
              :disabled="form.problems.length <= 1"
              @click="removeProblemRow(index)"
            >
              删除
            </el-button>
          </div>
          <el-button size="small" @click="addProblemRow">添加题目</el-button>
        </div>
        <p class="hint">修改后点击上方“保存配置”生效；发布后版本在比赛中固定。</p>
      </el-card>
    </template>
  </section>
</template>

<style scoped>
.admin-contest-detail {
  min-height: 240px;
  padding-top: 8px;
}

.back-links {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 12px;
}

.head h2 {
  margin: 0 0 6px;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.status {
  font-weight: 400;
}

.sub {
  margin: 0;
  font-size: 13px;
  color: #4e5969;
}

.actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.state {
  margin-bottom: 12px;
}

.summary {
  margin-bottom: 16px;
}

.lang-tag {
  margin-right: 4px;
}

.block {
  margin-bottom: 16px;
}

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
}

.hint {
  margin: -4px 0 12px;
  font-size: 12px;
  color: #86909c;
}

.bindings {
  width: 100%;
}

.binding-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.binding-input {
  width: 180px;
}

.binding-label {
  width: 100px;
}
</style>
