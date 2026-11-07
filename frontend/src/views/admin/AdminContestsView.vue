<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onMounted, reactive, ref } from 'vue'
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
import { LANGUAGE_LABELS } from '@/api/problems'
import { useAuthStore } from '@/stores/auth'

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

interface ProblemRow {
  problem_id: string
  version_id: string
  label: string
}

function defaultProblemRows(): ProblemRow[] {
  return ['A', 'B', 'C'].map((label) => ({ problem_id: '', version_id: '', label }))
}

const dialogVisible = ref(false)
const submitting = ref(false)
const formError = ref('')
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
  allowedLanguages: ['cpp17', 'python3'],
  problems: defaultProblemRows(),
})

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

async function load(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await adminListContests({
      status: filters.status || undefined,
      page: filters.page,
      page_size: filters.pageSize,
    })
    items.value = data.items
    total.value = data.total
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    loading.value = false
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
  form.allowedLanguages = ['cpp17', 'python3']
  form.problems = defaultProblemRows()
  formError.value = ''
  dialogVisible.value = true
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
    if (!/^[A-Z0-9]{1,8}$/.test(label)) {
      return '题目标号须为 1–8 位大写字母或数字'
    }
    if (labels.has(label)) return `题目标号 ${label} 重复`
    labels.add(label)
  }
  return null
}

async function submitCreate(): Promise<void> {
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
    allowed_languages: [...form.allowedLanguages],
    problems: form.problems.map((row) => ({
      problem_id: Number(row.problem_id),
      version_id: Number(row.version_id),
      label: row.label.trim(),
    })),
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
  actionError.value = ''
  try {
    const detail = await store.write((csrf) => adminPublishContest(row.id, csrf))
    ElMessage.success(`比赛「${detail.title}」已发布`)
    await load()
  } catch (error) {
    actionError.value = error instanceof ApiError ? error.message : '网络错误，发布失败'
  }
}

onMounted(load)
</script>

<template>
  <section class="admin-contests">
    <header class="head">
      <div>
        <h2>比赛管理</h2>
        <p class="meta">创建草稿比赛并绑定已发布题目版本；发布后配置在开赛前可调整。</p>
      </div>
      <el-button type="primary" @click="openCreate">新建比赛</el-button>
    </header>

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
      <el-button type="primary" :loading="loading" @click="search">刷新</el-button>
    </div>

    <el-alert v-if="errorMessage" type="error" :closable="false" :title="errorMessage" class="state">
      <el-button size="small" @click="load">重试</el-button>
    </el-alert>
    <el-alert v-if="actionError" type="error" :closable="false" :title="actionError" class="state" />

    <el-table v-if="!errorMessage" v-loading="loading" :data="items" empty-text="暂无比赛" class="table">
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
      <el-table-column label="阶段" width="90">
        <template #default="{ row }">{{ CONTEST_PHASE_LABELS[row.phase as ContestPhase] }}</template>
      </el-table-column>
      <el-table-column label="开始" width="180">
        <template #default="{ row }">{{ formatTime(row.start_at) }}</template>
      </el-table-column>
      <el-table-column label="结束" width="180">
        <template #default="{ row }">{{ formatTime(row.end_at) }}</template>
      </el-table-column>
      <el-table-column prop="problem_count" label="题数" width="80" />
      <el-table-column label="操作" width="170">
        <template #default="{ row }">
          <el-button size="small" @click="router.push(`/admin/contests/${row.id}`)">详情</el-button>
          <el-button
            v-if="row.status === 'draft'"
            size="small"
            type="success"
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

    <el-dialog v-model="dialogVisible" title="新建比赛" width="760px">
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

        <el-form-item label="允许语言">
          <el-checkbox-group v-model="form.allowedLanguages">
            <el-checkbox v-for="(label, key) in LANGUAGE_LABELS" :key="key" :value="key">
              {{ label }}
            </el-checkbox>
          </el-checkbox-group>
        </el-form-item>

        <el-form-item label="题目绑定" required>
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
  gap: 16px;
  margin-bottom: 12px;
}

.head h2 {
  margin: 0 0 6px;
}

.meta {
  margin: 0;
  font-size: 13px;
  color: #4e5969;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
}

.select {
  width: 150px;
}

.state {
  margin-bottom: 12px;
}

.table {
  background: #fff;
}

.table :deep(a) {
  color: #165dff;
  text-decoration: none;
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
