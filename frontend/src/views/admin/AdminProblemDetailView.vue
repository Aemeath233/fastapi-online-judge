<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { renderMarkdown } from '@/api/markdown'
import {
  DIFFICULTY_LABELS,
  LANGUAGE_LABELS,
  PROBLEM_STATUS_LABELS,
  adminGetProblem,
  adminGetVersion,
  archiveProblem,
  createVersion,
  publishVersion,
  updateProblem,
  updateVersion,
  uploadTestSuite,
  type AdminProblemDetail,
  type AdminVersionDetail,
  type AdminVersionSummary,
  type Checker,
  type Difficulty,
  type ProblemStatus,
  type SampleInput,
  type ValidationReport,
  type Visibility,
} from '@/api/problems'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const route = useRoute()
const router = useRouter()

const problemId = computed(() => String(route.params.id))

const loading = ref(false)
const errorMessage = ref('')
const problem = ref<AdminProblemDetail | null>(null)
const versions = ref<AdminVersionSummary[]>([])
const version = ref<AdminVersionDetail | null>(null)

const problemForm = reactive<{
  title: string
  slug: string
  difficulty: Difficulty
  visibility: Visibility
  tagsText: string
}>({ title: '', slug: '', difficulty: 'easy', visibility: 'private', tagsText: '' })

const versionForm = reactive<{
  statement_md: string
  input_spec_md: string
  output_spec_md: string
  hint_md: string
  samples: SampleInput[]
  cpu_ms: number
  wall_ms: number
  memory_bytes: number
  output_bytes: number
  checker: Checker
  allowed_languages: string[]
  test_suite_id: string | null
  change_note: string
}>({
  statement_md: '',
  input_spec_md: '',
  output_spec_md: '',
  hint_md: '',
  samples: [],
  cpu_ms: 1000,
  wall_ms: 3000,
  memory_bytes: 268435456,
  output_bytes: 4194304,
  checker: 'tokens',
  allowed_languages: ['cpp17', 'python3'],
  test_suite_id: null,
  change_note: '',
})

const savingProblem = ref(false)
const savingVersion = ref(false)
const publishing = ref(false)
const uploading = ref(false)
const creatingVersion = ref(false)
const archiving = ref(false)
let disposed = false
let lifecycle = 0
let loadSeq = 0
let versionSeq = 0

interface OperationScope {
  lifecycle: number
  routeName: typeof route.name
  userId: string | null
  session: number
  problemId: string
  versionId?: string
  versionSeq: number
}

function captureScope(versionId?: string): OperationScope {
  return {
    lifecycle,
    routeName: route.name,
    userId: store.user?.id ?? null,
    session: store.sessionGeneration,
    problemId: problemId.value,
    versionId,
    versionSeq,
  }
}

function pageValid(scope: OperationScope): boolean {
  return (
    !disposed &&
    store.isAuthenticated &&
    store.isAdmin &&
    scope.lifecycle === lifecycle &&
    scope.routeName === route.name &&
    scope.problemId === problemId.value &&
    scope.userId === (store.user?.id ?? null) &&
    scope.session === store.sessionGeneration
  )
}

function scopeValid(scope: OperationScope): boolean {
  return (
    pageValid(scope) &&
    problem.value?.id === scope.problemId &&
    (scope.versionId === undefined ||
      (scope.versionSeq === versionSeq &&
        scope.versionId === version.value?.id &&
        scope.problemId === version.value.problem_id))
  )
}
const uploadReport = ref<ValidationReport | null>(null)
const uploadError = ref('')
const publishErrors = ref<{ code: string; message: string; path?: string | null }[]>([])
const activeTab = ref<'content' | 'package'>('content')

const isDraft = computed(() => version.value?.status === 'draft')
const isArchived = computed(() => problem.value?.status === 'archived')
const statementPreview = computed(() => renderMarkdown(versionForm.statement_md))

function resetPageState(): void {
  problem.value = null
  versions.value = []
  version.value = null
  loading.value = false
  errorMessage.value = ''
  savingProblem.value = false
  savingVersion.value = false
  publishing.value = false
  uploading.value = false
  creatingVersion.value = false
  archiving.value = false
  uploadReport.value = null
  uploadError.value = ''
  publishErrors.value = []
  activeTab.value = 'content'
  problemForm.title = ''
  problemForm.slug = ''
  problemForm.difficulty = 'easy'
  problemForm.visibility = 'private'
  problemForm.tagsText = ''
}

async function loadProblem(scope: OperationScope = captureScope()): Promise<void> {
  if (!pageValid(scope) || !scope.problemId || scope.problemId === 'undefined') return
  const seq = ++loadSeq
  const selectedVersionSeq = versionSeq
  const valid = (): boolean => pageValid(scope) && seq === loadSeq
  loading.value = true
  errorMessage.value = ''
  try {
    const detail = await adminGetProblem(scope.problemId, { notifyUnauthorized: valid })
    if (!valid()) return
    if (detail.id !== scope.problemId) {
      errorMessage.value = '题目与当前页面不匹配，请重试'
      return
    }
    problem.value = detail
    problemForm.title = detail.title
    problemForm.slug = detail.slug
    problemForm.difficulty = detail.difficulty
    problemForm.visibility = detail.visibility
    problemForm.tagsText = detail.tags.map((tag) => tag.name).join(', ')
    versions.value = detail.versions ?? []
    if (selectedVersionSeq !== versionSeq) return
    const target =
      detail.draft_version ?? detail.published_version ?? versions.value[0] ?? null
    if (target) await selectVersion(target.id, scope)
    else version.value = null
  } catch (error) {
    if (!valid()) return
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (valid()) loading.value = false
  }
}

function fillVersion(detail: AdminVersionDetail) {
  version.value = detail
  versionForm.statement_md = detail.statement_md
  versionForm.input_spec_md = detail.input_spec_md
  versionForm.output_spec_md = detail.output_spec_md
  versionForm.hint_md = detail.hint_md ?? ''
  versionForm.samples = detail.samples.map((sample) => ({
    input: sample.input,
    output: sample.output,
    explanation: sample.explanation ?? null,
  }))
  versionForm.cpu_ms = detail.limits.cpu_ms
  versionForm.wall_ms = detail.limits.wall_ms
  versionForm.memory_bytes = detail.limits.memory_bytes
  versionForm.output_bytes = detail.limits.output_bytes
  versionForm.checker = detail.checker
  versionForm.allowed_languages = [...detail.allowed_languages]
  versionForm.test_suite_id = detail.test_suite_id ?? null
  versionForm.change_note = detail.change_note ?? ''
  uploadReport.value = null
  uploadError.value = ''
  publishErrors.value = []
}

async function selectVersion(
  id: string,
  scope: OperationScope = captureScope(),
): Promise<void> {
  if (!pageValid(scope)) return
  const seq = loadSeq
  const myVersionSeq = ++versionSeq
  const valid = (): boolean =>
    pageValid(scope) && seq === loadSeq && myVersionSeq === versionSeq
  try {
    const detail = await adminGetVersion(id, { notifyUnauthorized: valid })
    if (!valid()) return
    if (detail.id !== id || detail.problem_id !== scope.problemId) {
      ElMessage.error('版本不属于当前题目')
      return
    }
    fillVersion(detail)
  } catch (error) {
    if (!valid()) return
    ElMessage.error(error instanceof ApiError ? error.message : '版本加载失败')
  }
}

async function saveProblem() {
  if (savingProblem.value) return
  const scope = captureScope()
  const body = {
    title: problemForm.title.trim(),
    slug: problemForm.slug.trim(),
    difficulty: problemForm.difficulty,
    visibility: problemForm.visibility,
    tags: problemForm.tagsText
      .split(/[,，]/)
      .map((tag) => tag.trim())
      .filter(Boolean),
  }
  savingProblem.value = true
  try {
    const csrf = await store.ensureCsrf()
    if (!scopeValid(scope)) return
    const updated = await updateProblem(scope.problemId, body, csrf, {
      notifyUnauthorized: () => scopeValid(scope),
    })
    if (!scopeValid(scope)) return
    problem.value = updated
    ElMessage.success('题目信息已保存')
  } catch (error) {
    if (!scopeValid(scope)) return
    ElMessage.error(error instanceof ApiError ? error.message : '保存失败')
  } finally {
    if (scope.lifecycle === lifecycle) savingProblem.value = false
  }
}

function addSample() {
  versionForm.samples.push({ input: '', output: '', explanation: null })
}

function removeSample(index: number) {
  versionForm.samples.splice(index, 1)
}

function moveSample(index: number, offset: number) {
  const target = index + offset
  if (target < 0 || target >= versionForm.samples.length) return
  const [item] = versionForm.samples.splice(index, 1)
  versionForm.samples.splice(target, 0, item)
}

async function saveVersion() {
  const versionId = version.value?.id
  if (!versionId || savingVersion.value) return
  const scope = captureScope(versionId)
  const body = {
    statement_md: versionForm.statement_md,
    input_spec_md: versionForm.input_spec_md,
    output_spec_md: versionForm.output_spec_md,
    hint_md: versionForm.hint_md || null,
    samples: versionForm.samples.map((sample) => ({ ...sample })),
    limits: {
      cpu_ms: versionForm.cpu_ms,
      wall_ms: versionForm.wall_ms,
      memory_bytes: versionForm.memory_bytes,
      output_bytes: versionForm.output_bytes,
    },
    checker: versionForm.checker,
    allowed_languages: [...versionForm.allowed_languages],
    test_suite_id: versionForm.test_suite_id ? Number(versionForm.test_suite_id) : null,
    change_note: versionForm.change_note || null,
  }
  savingVersion.value = true
  publishErrors.value = []
  try {
    const csrf = await store.ensureCsrf()
    if (!scopeValid(scope)) return
    const detail = await updateVersion(versionId, body, csrf, {
      notifyUnauthorized: () => scopeValid(scope),
    })
    if (!scopeValid(scope)) return
    fillVersion(detail)
    ElMessage.success('草稿已保存')
    await loadProblem(scope)
  } catch (error) {
    if (!scopeValid(scope)) return
    ElMessage.error(error instanceof ApiError ? error.message : '保存失败')
  } finally {
    if (scope.lifecycle === lifecycle) savingVersion.value = false
  }
}

async function publish() {
  const versionId = version.value?.id
  if (!versionId || publishing.value) return
  const scope = captureScope(versionId)
  publishing.value = true
  publishErrors.value = []
  try {
    const csrf = await store.ensureCsrf()
    if (!scopeValid(scope)) return
    await publishVersion(versionId, csrf, {
      notifyUnauthorized: () => scopeValid(scope),
    })
    if (!scopeValid(scope)) return
    ElMessage.success('版本已发布')
    await loadProblem(scope)
  } catch (error) {
    if (!scopeValid(scope)) return
    if (error instanceof ApiError && error.code === 'VALIDATION_ERROR') {
      const details = error.details as { errors?: typeof publishErrors.value } | null
      publishErrors.value = details?.errors ?? []
      ElMessage.error('发布前校验未通过')
    } else {
      ElMessage.error(error instanceof ApiError ? error.message : '发布失败')
    }
  } finally {
    if (scope.lifecycle === lifecycle) publishing.value = false
  }
}

async function newVersion() {
  if (creatingVersion.value || publishing.value) return
  const scope = captureScope()
  creatingVersion.value = true
  try {
    const csrf = await store.ensureCsrf()
    if (!scopeValid(scope)) return
    const created = await createVersion(scope.problemId, '新建修订版本', csrf, {
      notifyUnauthorized: () => scopeValid(scope),
    })
    if (!scopeValid(scope)) return
    ElMessage.success(`已创建 v${created.version_no}`)
    // 详情接口已包含当前草稿，由原页面作用域完成刷新和选版。
    await loadProblem(scope)
  } catch (error) {
    if (!scopeValid(scope)) return
    ElMessage.error(error instanceof ApiError ? error.message : '创建版本失败')
  } finally {
    if (scope.lifecycle === lifecycle) creatingVersion.value = false
  }
}

async function onFileChange(event: Event) {
  if (uploading.value) return
  const versionId = version.value?.id
  const scope = captureScope(versionId)
  const options = { notifyUnauthorized: () => scopeValid(scope) }
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  uploading.value = true
  uploadReport.value = null
  uploadError.value = ''
  try {
    const csrf = await store.ensureCsrf()
    if (!scopeValid(scope)) return
    const result = await uploadTestSuite(scope.problemId, file, csrf, options)
    if (!scopeValid(scope)) return
    uploadReport.value = result.report
    versionForm.test_suite_id = result.test_suite_id
    // 上传成功后立即把测试集绑定到当前草稿（避免用户忘记保存导致发布校验失败）
    if (versionId && version.value?.status === 'draft') {
      const bound = await updateVersion(
        versionId,
        { test_suite_id: Number(result.test_suite_id) },
        csrf,
        options,
      )
      if (!scopeValid(scope)) return
      version.value = bound
      versionForm.test_suite_id = version.value.test_suite_id ?? result.test_suite_id
    }
    ElMessage.success(`数据包已上传（${result.report.case_count} 个测试点）`)
  } catch (error) {
    if (!scopeValid(scope)) return
    if (error instanceof ApiError) {
      const details = error.details as { errors?: { code: string; message: string; path?: string }[] } | null
      uploadReport.value = details?.errors
        ? {
            ok: false,
            case_count: 0,
            file_count: 0,
            total_bytes: 0,
            content_hash: '',
            manifest: null,
            errors: details.errors,
            warnings: [],
          }
        : null
      uploadError.value = `${error.code}: ${error.message}`
    } else {
      uploadError.value = '网络错误，请稍后重试'
    }
  } finally {
    if (scope.lifecycle === lifecycle) uploading.value = false
  }
}

async function onArchive() {
  if (!problem.value || archiving.value) return
  const scope = captureScope()
  archiving.value = true
  try {
    await ElMessageBox.confirm('归档后题目将从公开题库移除，确认继续？', '归档题目', {
      type: 'warning',
      confirmButtonText: '归档',
      cancelButtonText: '取消',
    })
  } catch {
    if (scope.lifecycle === lifecycle) archiving.value = false
    return
  }
  // 确认期间可能离页、切题、换号或重新登录：只有原作用域仍有效才继续
  if (!scopeValid(scope)) {
    if (scope.lifecycle === lifecycle) archiving.value = false
    return
  }
  try {
    const csrf = await store.ensureCsrf()
    if (!scopeValid(scope)) return
    await archiveProblem(scope.problemId, csrf, {
      notifyUnauthorized: () => scopeValid(scope),
    })
    if (!scopeValid(scope)) return
    ElMessage.success('题目已归档')
    await loadProblem(scope)
  } catch (error) {
    if (!scopeValid(scope)) return
    ElMessage.error(error instanceof ApiError ? error.message : '归档失败')
  } finally {
    if (scope.lifecycle === lifecycle) archiving.value = false
  }
}

function formatBytes(value: number): string {
  if (value >= 1024 * 1024) return `${Math.round(value / 1024 / 1024)} MiB`
  return `${Math.round(value / 1024)} KiB`
}

watch(
  [problemId, () => store.user?.id, () => store.isAdmin, () => store.sessionGeneration],
  () => {
    lifecycle += 1
    loadSeq += 1
    versionSeq += 1
    resetPageState()
    void loadProblem()
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  disposed = true
  lifecycle += 1
  loadSeq += 1
  versionSeq += 1
})
</script>

<template>
  <section v-loading="loading" class="admin-detail">
    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    >
      <el-button size="small" @click="loadProblem()">重试</el-button>
    </el-alert>

    <template v-else-if="problem">
      <header class="head">
        <div>
          <h2>
            {{ problem.title }}
            <el-tag size="small" class="status" :type="problem.status === 'published' ? 'success' : problem.status === 'archived' ? 'danger' : 'info'">
              {{ PROBLEM_STATUS_LABELS[problem.status as ProblemStatus] }}
            </el-tag>
          </h2>
          <p class="sub">
            slug：{{ problem.slug }} · 可见性：{{ problem.visibility === 'public' ? '公开' : '私有' }}
            · 版本数：{{ problem.versions_count }}
          </p>
        </div>
        <div class="actions">
          <el-button @click="router.push('/admin/problems')">返回列表</el-button>
          <el-button type="danger" plain :disabled="isArchived || archiving" @click="onArchive">归档</el-button>
        </div>
      </header>

      <el-alert
        v-if="isArchived"
        type="warning"
        :closable="false"
        title="题目已归档，仅保留查看与历史记录。"
        class="state"
      />

      <el-card class="block" shadow="never">
        <template #header><strong>题目信息</strong></template>
        <el-form label-width="88px" class="problem-form" @submit.prevent>
          <el-form-item label="标题">
            <el-input v-model="problemForm.title" :disabled="isArchived" />
          </el-form-item>
          <el-form-item label="slug">
            <el-input v-model="problemForm.slug" :disabled="isArchived" />
          </el-form-item>
          <el-form-item label="难度">
            <el-select v-model="problemForm.difficulty" :disabled="isArchived">
              <el-option
                v-for="(label, value) in DIFFICULTY_LABELS"
                :key="value"
                :label="label"
                :value="value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="可见性">
            <el-radio-group v-model="problemForm.visibility" :disabled="isArchived">
              <el-radio value="private">私有</el-radio>
              <el-radio value="public">公开</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="标签">
            <el-input v-model="problemForm.tagsText" placeholder="逗号分隔，例如：入门, 模拟" :disabled="isArchived" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="savingProblem" :disabled="isArchived || savingProblem" @click="saveProblem">
              保存题目信息
            </el-button>
          </el-form-item>
        </el-form>
      </el-card>

      <el-card class="block" shadow="never">
        <template #header>
          <div class="block-head">
            <strong>版本</strong>
            <el-button size="small" type="primary" :disabled="isArchived || creatingVersion" @click="newVersion">
              新建版本
            </el-button>
          </div>
        </template>
        <el-table :data="versions" row-key="id" size="small" @row-click="(row: AdminVersionSummary) => selectVersion(row.id)">
          <el-table-column prop="version_no" label="版本" width="80" />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">{{ row.status === 'draft' ? '草稿' : '已发布' }}</template>
          </el-table-column>
          <el-table-column label="当前" width="80">
            <template #default="{ row }">{{ row.is_current ? '是' : '—' }}</template>
          </el-table-column>
          <el-table-column prop="published_at" label="发布时间" min-width="200">
            <template #default="{ row }">{{ row.published_at ?? '—' }}</template>
          </el-table-column>
          <el-table-column prop="change_note" label="变更说明" min-width="160">
            <template #default="{ row }">{{ row.change_note ?? '—' }}</template>
          </el-table-column>
        </el-table>
      </el-card>

      <el-card v-if="version" class="block" shadow="never">
        <template #header>
          <div class="block-head">
            <strong>
              v{{ version.version_no }} 编辑（{{ version.status === 'draft' ? '草稿' : '已发布 · 只读' }}）
            </strong>
            <div>
              <el-button v-if="isDraft" type="primary" :loading="savingVersion" :disabled="savingVersion" @click="saveVersion">
                保存草稿
              </el-button>
              <el-button v-if="isDraft" type="success" :loading="publishing" :disabled="publishing" @click="publish">
                发布
              </el-button>
            </div>
          </div>
        </template>

        <el-alert
          v-for="item in publishErrors"
          :key="`${item.code}-${item.path}`"
          type="error"
          :closable="false"
          class="error-item"
          :title="`${item.code}：${item.message}${item.path ? `（字段 ${item.path}）` : ''}`"
        />

        <el-tabs v-model="activeTab">
          <el-tab-pane label="内容" name="content">
            <el-form label-position="top" :disabled="!isDraft" @submit.prevent>
              <el-form-item label="题目描述（Markdown）">
                <el-input v-model="versionForm.statement_md" type="textarea" :rows="8" />
              </el-form-item>
              <el-form-item label="输入格式">
                <el-input v-model="versionForm.input_spec_md" type="textarea" :rows="4" />
              </el-form-item>
              <el-form-item label="输出格式">
                <el-input v-model="versionForm.output_spec_md" type="textarea" :rows="4" />
              </el-form-item>
              <el-form-item label="提示">
                <el-input v-model="versionForm.hint_md" type="textarea" :rows="3" />
              </el-form-item>

              <el-form-item label="样例">
                <div class="samples">
                  <div v-for="(sample, index) in versionForm.samples" :key="index" class="sample-row">
                    <div class="sample-fields">
                      <el-input v-model="sample.input" type="textarea" :rows="2" placeholder="输入" />
                      <el-input v-model="sample.output" type="textarea" :rows="2" placeholder="输出" />
                      <el-input v-model="sample.explanation" placeholder="说明（可选）" />
                    </div>
                    <div class="sample-actions">
                      <el-button size="small" :disabled="index === 0" @click="moveSample(index, -1)">上移</el-button>
                      <el-button size="small" :disabled="index === versionForm.samples.length - 1" @click="moveSample(index, 1)">下移</el-button>
                      <el-button size="small" type="danger" plain @click="removeSample(index)">删除</el-button>
                    </div>
                  </div>
                  <el-button size="small" @click="addSample">添加样例</el-button>
                </div>
              </el-form-item>

              <div class="grid">
                <el-form-item label="CPU 时间（ms）">
                  <el-input-number v-model="versionForm.cpu_ms" :min="100" :max="60000" :step="100" />
                </el-form-item>
                <el-form-item label="总耗时（ms）">
                  <el-input-number v-model="versionForm.wall_ms" :min="100" :max="60000" :step="100" />
                </el-form-item>
                <el-form-item label="内存（字节）">
                  <el-input-number v-model="versionForm.memory_bytes" :min="1048576" :max="1073741824" :step="1048576" />
                </el-form-item>
                <el-form-item label="输出上限（字节）">
                  <el-input-number v-model="versionForm.output_bytes" :min="1024" :max="67108864" :step="1024" />
                </el-form-item>
              </div>

              <div class="grid">
                <el-form-item label="比对方式">
                  <el-select v-model="versionForm.checker">
                    <el-option label="tokens（忽略行尾空白）" value="tokens" />
                    <el-option label="exact（逐字节）" value="exact" />
                  </el-select>
                </el-form-item>
                <el-form-item label="支持语言">
                  <el-checkbox-group v-model="versionForm.allowed_languages">
                    <el-checkbox v-for="(label, key) in LANGUAGE_LABELS" :key="key" :value="key">
                      {{ label }}
                    </el-checkbox>
                  </el-checkbox-group>
                </el-form-item>
              </div>

              <el-form-item label="变更说明">
                <el-input v-model="versionForm.change_note" maxlength="200" />
              </el-form-item>
            </el-form>

            <div v-if="versionForm.statement_md" class="preview">
              <p class="caption">题面预览</p>
              <div class="markdown" v-html="statementPreview" />
            </div>
          </el-tab-pane>

          <el-tab-pane label="测试数据" name="package">
            <div class="upload-row">
              <label class="upload-label">
                <input type="file" accept=".zip" :disabled="!isDraft || uploading" @change="onFileChange" />
                <el-button type="primary" :loading="uploading" :disabled="!isDraft">上传数据包（.zip）</el-button>
              </label>
              <span class="hint">manifest.json + tests/*.in|out；成功后自动绑定到当前草稿。</span>
            </div>

            <p class="bound">
              已绑定测试集：
              <strong>{{ versionForm.test_suite_id ?? '未绑定' }}</strong>
            </p>

            <el-alert v-if="uploadError" type="error" :closable="false" :title="uploadError" class="error-item" />

            <div v-if="uploadReport" class="report">
              <p>
                校验结果：
                <el-tag size="small" :type="uploadReport.ok ? 'success' : 'danger'">
                  {{ uploadReport.ok ? '通过' : '未通过' }}
                </el-tag>
                <span class="report-meta">
                  {{ uploadReport.case_count }} 个测试点 · {{ uploadReport.file_count }} 个文件 ·
                  {{ formatBytes(uploadReport.total_bytes) }}
                </span>
              </p>
              <p v-if="uploadReport.content_hash" class="hash">指纹：{{ uploadReport.content_hash }}</p>
              <ul v-if="uploadReport.errors.length" class="report-list errors">
                <li v-for="(item, index) in uploadReport.errors" :key="`e-${index}`">
                  <strong>{{ item.code }}</strong>：{{ item.message }}
                  <span v-if="item.path">（{{ item.path }}）</span>
                </li>
              </ul>
              <ul v-if="uploadReport.warnings.length" class="report-list warnings">
                <li v-for="(item, index) in uploadReport.warnings" :key="`w-${index}`">
                  <strong>{{ item.code }}</strong>：{{ item.message }}
                  <span v-if="item.path">（{{ item.path }}）</span>
                </li>
              </ul>
            </div>
          </el-tab-pane>
        </el-tabs>
      </el-card>
    </template>
  </section>
</template>

<style scoped>
.admin-detail {
  min-height: 240px;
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
}

.block {
  margin-bottom: 16px;
}

.block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.problem-form {
  max-width: 720px;
}

.samples {
  width: 100%;
}

.sample-row {
  border: 1px solid #e5e6eb;
  border-radius: 6px;
  padding: 10px;
  margin-bottom: 8px;
}

.sample-fields {
  display: grid;
  grid-template-columns: 1fr 1fr 1fr;
  gap: 8px;
}

.sample-actions {
  margin-top: 8px;
  display: flex;
  gap: 8px;
}

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
}

.preview {
  border-top: 1px dashed #e5e6eb;
  margin-top: 12px;
  padding-top: 12px;
}

.caption {
  margin: 0 0 6px;
  font-size: 13px;
  color: #4e5969;
}

.markdown :deep(pre) {
  background: #f6f7f9;
  padding: 12px;
  border-radius: 6px;
  overflow: auto;
}

.upload-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.upload-label input {
  display: none;
}

.hint {
  font-size: 13px;
  color: #4e5969;
}

.bound {
  margin: 12px 0;
  font-size: 13px;
}

.error-item {
  margin: 8px 0;
}

.report {
  border: 1px solid #e5e6eb;
  border-radius: 6px;
  padding: 12px;
  margin-top: 8px;
}

.report-meta {
  margin-left: 8px;
  font-size: 13px;
  color: #4e5969;
}

.hash {
  font-size: 12px;
  color: #4e5969;
  word-break: break-all;
}

.report-list {
  margin: 8px 0 0;
  padding-left: 18px;
  font-size: 13px;
}

.report-list.errors li {
  color: #c45656;
}

.report-list.warnings li {
  color: #b88230;
}

.state {
  margin-bottom: 12px;
}
</style>
