<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import {
  CONTEST_PHASE_LABELS,
  CONTEST_STATUS_LABELS,
  adminCreateContest,
  adminListContests,
  adminPublishContest,
  fromDateTimeLocal,
  type AdminContestSummary,
  type ContestCreateRequest,
  type ContestPhase,
  type ContestStatus,
} from '@/api/contests'
import { ApiError } from '@/api/http'
import ContestProblemBindings from '@/components/ContestProblemBindings.vue'
import OjIcon from '@/components/OjIcon.vue'
import {
  newBindingRow,
  toContestProblemWrites,
  validateBindingRows,
  type ContestBindingRow,
} from '@/components/contestBindings'
import { useAuthStore } from '@/stores/auth'

import { useLatestRead } from '@/composables/latestRead'

const store = useAuthStore()
const router = useRouter()

const loading = ref(false)
const errorMessage = ref('')
const actionError = ref('')
const items = ref<AdminContestSummary[]>([])
const total = ref(0)

const filters = reactive<{
  status: ContestStatus | ''
  page: number
  pageSize: number
}>({ status: '', page: 1, pageSize: 20 })

const dialogVisible = ref(false)
const submitting = ref(false)
const publishingId = ref<string | null>(null)
const formError = ref('')
const form = reactive<{
  title: string
  description_md: string
  startAt: string
  endAt: string
  registrationOpenAt: string
  registrationCloseAt: string
  penaltySeconds: number
  problems: ContestBindingRow[]
}>({
  title: '',
  description_md: '',
  startAt: '',
  endAt: '',
  registrationOpenAt: '',
  registrationCloseAt: '',
  penaltySeconds: 1200,
  problems: [newBindingRow({ label: 'A' })],
})

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

const listRequest = useLatestRead()

async function load(): Promise<void> {
  const generation = store.sessionGeneration
  const { current, options } = listRequest.begin(() => store.sessionGeneration === generation)
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await adminListContests({
      status: filters.status || undefined,
      page: filters.page,
      page_size: filters.pageSize,
    }, options)
    if (!current()) return
    items.value = data.items
    total.value = data.total
  } catch (error) {
    if (!current()) return
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (current()) loading.value = false
  }
}

function search(): void {
  filters.page = 1
  void load()
}

function onPageChange(page: number): void {
  filters.page = page
  void load()
}

function openCreate(): void {
  form.title = ''
  form.description_md = ''
  form.startAt = ''
  form.endAt = ''
  form.registrationOpenAt = ''
  form.registrationCloseAt = ''
  form.penaltySeconds = 1200
  form.problems = [newBindingRow({ label: 'A' })]
  formError.value = ''
  dialogVisible.value = true
}

function validateForm(): string | null {
  if (!form.title.trim()) return '标题不能为空'
  if (!form.startAt || !form.endAt || !form.registrationOpenAt) {
    return '开始时间、结束时间与报名开始时间为必填'
  }
  const startAt = fromDateTimeLocal(form.startAt)
  const endAt = fromDateTimeLocal(form.endAt)
  const registrationOpenAt = fromDateTimeLocal(form.registrationOpenAt)
  if (!startAt || !endAt || !registrationOpenAt) return '时间格式不正确'
  if (new Date(startAt) >= new Date(endAt)) return '结束时间必须晚于开始时间'
  if (form.registrationOpenAt && form.registrationCloseAt) {
    const closeAt = fromDateTimeLocal(form.registrationCloseAt)
    if (!closeAt) return '报名截止时间格式不正确'
    if (new Date(registrationOpenAt) > new Date(closeAt)) {
      return '报名截止时间不能早于报名开始时间'
    }
  }
  if (form.penaltySeconds < 0 || form.penaltySeconds > 7200) {
    return '罚时须在 0–7200 秒之间'
  }
  return validateBindingRows(form.problems)
}

async function submitCreate(): Promise<void> {
  if (submitting.value) return
  formError.value = ''
  const message = validateForm()
  if (message) {
    formError.value = message
    return
  }
  const startAt = fromDateTimeLocal(form.startAt)
  const endAt = fromDateTimeLocal(form.endAt)
  const registrationOpenAt = fromDateTimeLocal(form.registrationOpenAt)
  if (!startAt || !endAt || !registrationOpenAt) {
    formError.value = '时间格式不正确'
    return
  }
  const body: ContestCreateRequest = {
    title: form.title.trim(),
    description_md: form.description_md,
    start_at: startAt,
    end_at: endAt,
    registration_open_at: registrationOpenAt,
    registration_close_at: fromDateTimeLocal(form.registrationCloseAt),
    penalty_seconds: form.penaltySeconds,
    problems: toContestProblemWrites(form.problems),
  }
  submitting.value = true
  try {
    const created = await store.write((csrf) => adminCreateContest(body, csrf))
    ElMessage.success(`比赛「${created.title}」已创建为草稿`)
    dialogVisible.value = false
    await load()
  } catch (error) {
    formError.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    submitting.value = false
  }
}

async function publish(row: AdminContestSummary): Promise<void> {
  if (publishingId.value !== null) return
  publishingId.value = row.id
  actionError.value = ''
  try {
    const detail = await store.write((csrf) => adminPublishContest(row.id, csrf))
    ElMessage.success(`比赛「${detail.title}」已发布`)
    await load()
  } catch (error) {
    actionError.value = error instanceof ApiError ? error.message : '网络错误，发布失败'
  } finally {
    publishingId.value = null
  }
}

watch([() => store.user?.id, () => store.sessionGeneration], () => {
  items.value = []
  total.value = 0
  filters.page = 1
  void load()
}, { immediate: true })
</script>

<template>
  <section class="admin-contests oj-fade-up">
    <header class="head">
      <div>
        <h2><OjIcon name="trophy" :size="20" />比赛管理</h2>
        <p class="meta">创建草稿比赛并绑定已发布题目版本；发布后配置在开赛前可调整。</p>
      </div>
      <el-button type="primary" class="oj-pressable" @click="openCreate">新建比赛</el-button>
    </header>

    <div class="filter-panel">
      <div class="filters">
        <el-select v-model="filters.status" placeholder="状态" clearable class="select" @change="search">
          <el-option label="全部状态" value="" />
          <el-option
            v-for="(label, value) in CONTEST_STATUS_LABELS"
            :key="value"
            :label="label"
            :value="value"
          />
        </el-select>
        <el-button type="primary" class="oj-pressable" :loading="loading" @click="search">刷新</el-button>
      </div>
    </div>

    <el-alert v-if="errorMessage" type="error" :closable="false" :title="errorMessage" class="state">
      <el-button size="small" @click="load">重试</el-button>
    </el-alert>
    <el-alert v-if="actionError" type="error" :closable="false" :title="actionError" class="state" />

    <el-table v-if="!errorMessage" v-loading="loading" :data="items" empty-text="暂无比赛" class="table oj-table">
      <el-table-column prop="id" label="#" width="70" />
      <el-table-column label="标题" min-width="200">
        <template #default="{ row }">
          <router-link :to="`/admin/contests/${row.id}`">{{ row.title }}</router-link>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag
            size="small"
            :type="row.status === 'published' ? 'success' : row.status === 'cancelled' ? 'danger' : 'info'"
          >
            {{ CONTEST_STATUS_LABELS[row.status as ContestStatus] }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="阶段" width="108">
        <template #default="{ row }">
          <span class="phase-pill" :class="`phase-pill--${row.phase}`">
            <span v-if="row.phase === 'running'" class="live-dot oj-pulse-ring" aria-hidden="true" />
            {{ CONTEST_PHASE_LABELS[row.phase as ContestPhase] }}
          </span>
        </template>
      </el-table-column>
      <el-table-column label="开始" width="180">
        <template #default="{ row }"><span class="tabular-time">{{ formatTime(row.start_at) }}</span></template>
      </el-table-column>
      <el-table-column label="结束" width="180">
        <template #default="{ row }"><span class="tabular-time">{{ formatTime(row.end_at) }}</span></template>
      </el-table-column>
      <el-table-column prop="problem_count" label="题数" width="80" />
      <el-table-column label="操作" width="170">
        <template #default="{ row }">
          <el-button size="small" @click="router.push(`/admin/contests/${row.id}`)">详情</el-button>
          <el-button
            v-if="row.status === 'draft'"
            size="small"
            type="success"
            :loading="publishingId === row.id"
            :disabled="publishingId !== null"
            @click="publish(row)"
          >
            发布
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <div v-if="!errorMessage" class="pager">
      <el-pagination
        background
        layout="total, sizes, prev, pager, next"
        :total="total"
        :current-page="filters.page"
        :page-size="filters.pageSize"
        :page-sizes="[10, 20, 50]"
        @current-change="onPageChange"
        @size-change="
          (size: number) => {
            filters.pageSize = size
            filters.page = 1
            void load()
          }
        "
      />
    </div>

    <el-dialog v-model="dialogVisible" title="新建比赛" width="860px" destroy-on-close>
      <el-form label-width="120px" @submit.prevent>
        <el-form-item label="标题" required>
          <el-input v-model="form.title" maxlength="120" placeholder="例如：校内 ACM 周赛" />
        </el-form-item>
        <el-form-item label="比赛说明">
          <el-input v-model="form.description_md" type="textarea" :rows="3" placeholder="Markdown" />
        </el-form-item>

        <div class="grid">
          <el-form-item label="开始时间" required>
            <el-input v-model="form.startAt" type="datetime-local" />
          </el-form-item>
          <el-form-item label="结束时间" required>
            <el-input v-model="form.endAt" type="datetime-local" />
          </el-form-item>
          <el-form-item label="报名开始" required>
            <el-input v-model="form.registrationOpenAt" type="datetime-local" />
          </el-form-item>
          <el-form-item label="报名截止">
            <el-input v-model="form.registrationCloseAt" type="datetime-local" />
          </el-form-item>
        </div>
        <p class="hint">按本地时区填写，提交时转换为 UTC ISO；报名截止留空时默认与结束时间一致。</p>

        <el-form-item label="罚时（秒）">
          <el-input-number v-model="form.penaltySeconds" :min="0" :max="7200" :step="60" />
        </el-form-item>

        <el-form-item label="题目绑定" required>
          <ContestProblemBindings v-model="form.problems" />
        </el-form-item>
      </el-form>

      <el-alert v-if="formError" type="error" :closable="false" :title="formError" />
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitCreate">创建草稿</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.admin-contests {
  padding-top: 8px;
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
  margin-bottom: 16px;
}

.head h2 {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 4px;
}

.meta {
  margin: 0;
  font-size: 13px;
  color: var(--muted);
}

.filter-panel {
  padding: 14px 16px;
  margin-bottom: 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-xs);
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.select {
  width: 150px;
}

.state {
  margin-bottom: 12px;
}

.table {
  background: var(--surface);
}

.table :deep(a) {
  color: var(--accent-strong);
  font-weight: 500;
  text-decoration: none;
}

.table :deep(a:hover) {
  text-decoration: underline;
}

.phase-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  background: var(--subtle);
  color: var(--muted);
}

.phase-pill--running {
  background: var(--easy-soft);
  color: var(--easy);
}

.phase-pill--upcoming {
  background: var(--info-soft);
  color: var(--info);
}

.live-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.tabular-time {
  font-variant-numeric: tabular-nums;
  color: var(--muted);
  font-size: 13px;
}

.pager {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
}

.hint {
  margin: -4px 0 12px;
  font-size: 12px;
  color: var(--muted);
}

@media (max-width: 640px) {
  .grid {
    grid-template-columns: 1fr;
  }
}
</style>
