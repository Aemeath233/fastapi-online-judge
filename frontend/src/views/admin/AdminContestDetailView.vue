<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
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
import ContestProblemBindings from '@/components/ContestProblemBindings.vue'
import {
  newBindingRow,
  toContestProblemWrites,
  validateBindingRows,
  type ContestBindingRow,
} from '@/components/contestBindings'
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
const writing = computed(() => saving.value || publishing.value || cancelling.value)
const savedForm = ref('')

const form = reactive<{
  title: string
  description_md: string
  startAt: string
  endAt: string
  registrationOpenAt: string
  registrationCloseAt: string
  penaltySeconds: number
  allowedLanguages: string[]
  problems: ContestBindingRow[]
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

// 页面代次：切换比赛或卸载后递增，旧详情与旧操作的响应不得回填新页面
let pageSeq = 0
let loadedSession: number | undefined
let loadedUser: string | undefined
const loadedContestId = ref<string | null>(null)

/** 当前比赛详情已加载，且仍是当前路由指向的比赛，才允许提交操作。 */
const pageReady = computed(
  () =>
    loadedContestId.value !== null &&
    loadedContestId.value === contestId.value &&
    contest.value?.id === loadedContestId.value,
)

/** 操作发起后页面已切换/卸载：静默丢弃，不展示错误也不更新状态。 */
class StalePageError extends Error {}

function ownsPage(id: string, seq: number): boolean {
  return seq === pageSeq && id === contestId.value &&
    loadedSession === store.sessionGeneration && loadedUser === store.user?.id
}

function assertPage(id: string, seq: number): void {
  if (!ownsPage(id, seq)) throw new StalePageError()
}

function resetForm(): void {
  form.title = ''
  form.description_md = ''
  form.startAt = ''
  form.endAt = ''
  form.registrationOpenAt = ''
  form.registrationCloseAt = ''
  form.penaltySeconds = 1200
  form.allowedLanguages = []
  form.problems = []
}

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
  form.problems = detail.problems.map((item) =>
    newBindingRow({
      problemId: String(item.problem_id),
      versionId: String(item.version_id),
      label: item.label,
      title: item.problem_title,
      slug: item.problem_slug,
      versionNo: item.version_no,
    }),
  )
  savedForm.value = signature()
}

function signature(): string {
  return JSON.stringify({ ...form, problems: toContestProblemWrites(form.problems) })
}

async function load(): Promise<void> {
  const id = contestId.value
  const seq = ++pageSeq
  loadedSession = store.sessionGeneration
  loadedUser = store.user?.id
  loading.value = true
  errorMessage.value = ''
  actionError.value = ''
  contest.value = null
  loadedContestId.value = null
  saving.value = false
  publishing.value = false
  cancelling.value = false
  resetForm()
  try {
    const detail = await adminGetContest(id)
    if (!ownsPage(id, seq)) return
    fill(detail)
    loadedContestId.value = id
  } catch (error) {
    if (!ownsPage(id, seq)) return
    errorMessage.value = describeError(error)
  } finally {
    if (ownsPage(id, seq)) loading.value = false
  }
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
  return validateBindingRows(form.problems)
}

async function save(): Promise<void> {
  if (writing.value || !editable.value || !pageReady.value) return
  const targetId = contestId.value
  const seq = pageSeq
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
    problems: toContestProblemWrites(form.problems),
  }
  saving.value = true
  try {
    const updated = await store.write(async (csrf) => {
      // CSRF 获取/刷新后、真正发送前复核页面仍归本次操作所有
      assertPage(targetId, seq)
      return adminUpdateContest(targetId, body, csrf)
    })
    if (!ownsPage(targetId, seq)) return
    fill(updated)
    ElMessage.success('比赛配置已保存')
  } catch (error) {
    if (error instanceof StalePageError || !ownsPage(targetId, seq)) return
    actionError.value = describeError(error)
  } finally {
    if (ownsPage(targetId, seq)) saving.value = false
  }
}

async function publish(): Promise<void> {
  if (writing.value || !pageReady.value || !canPublish.value) return
  if (signature() !== savedForm.value) {
    actionError.value = '有未保存的修改，请先保存配置再发布。'
    return
  }
  const targetId = contestId.value
  const seq = pageSeq
  actionError.value = ''
  publishing.value = true
  try {
    const updated = await store.write(async (csrf) => {
      assertPage(targetId, seq)
      return adminPublishContest(targetId, csrf)
    })
    if (!ownsPage(targetId, seq)) return
    fill(updated)
    ElMessage.success('比赛已发布')
  } catch (error) {
    if (error instanceof StalePageError || !ownsPage(targetId, seq)) return
    actionError.value = describeError(error)
  } finally {
    if (ownsPage(targetId, seq)) publishing.value = false
  }
}

async function cancel(): Promise<void> {
  if (writing.value || !pageReady.value || !canCancel.value) return
  const targetId = contestId.value
  const seq = pageSeq
  cancelling.value = true
  try {
    await ElMessageBox.confirm(
      '取消后比赛将从公开列表隐藏，题面、提交与榜单全部拒绝写入，确认继续？',
      '取消比赛',
      { type: 'warning', confirmButtonText: '取消比赛', cancelButtonText: '返回' },
    )
  } catch {
    if (ownsPage(targetId, seq)) cancelling.value = false
    return
  }
  // 确认弹窗挂起期间可能已切换比赛或离页
  if (!ownsPage(targetId, seq)) return
  actionError.value = ''
  try {
    const updated = await store.write(async (csrf) => {
      assertPage(targetId, seq)
      return adminCancelContest(targetId, csrf)
    })
    if (!ownsPage(targetId, seq)) return
    fill(updated)
    ElMessage.success('比赛已取消')
  } catch (error) {
    if (error instanceof StalePageError || !ownsPage(targetId, seq)) return
    actionError.value = describeError(error)
  } finally {
    if (ownsPage(targetId, seq)) cancelling.value = false
  }
}

watch(
  [() => route.params.id, () => store.sessionGeneration, () => store.user?.id],
  ([id]) => {
    if (typeof id === 'string' && id) void load()
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  pageSeq += 1 // 离页作废旧详情与在途操作
})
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
            :disabled="writing"
            @click="publish"
          >
            发布
          </el-button>
          <el-button
            v-if="canCancel && contest.status !== 'cancelled'"
            type="danger"
            plain
            :loading="cancelling"
            :disabled="writing"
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
        <el-form label-width="120px" :disabled="!editable || writing" @submit.prevent>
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
        <ContestProblemBindings
          :key="contestId"
          v-model="form.problems"
          :disabled="!editable || writing"
        />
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
</style>
