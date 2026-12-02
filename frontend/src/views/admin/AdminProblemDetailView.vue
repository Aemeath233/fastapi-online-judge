<script setup lang="ts">
import { ElMessage, ElMessageBox, type InputInstance } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, reactive, ref, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { hasSampleMarker, problemStatementSource, SAMPLE_MARKER } from '@/api/markdown'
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
  type Checker,
  type Difficulty,
  type SampleInput,
  type ValidationReport,
  type Visibility,
} from '@/api/problems'
import ProblemStatement from '@/components/ProblemStatement.vue'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const route = useRoute()
const router = useRouter()

const problemId = computed(() => String(route.params.id))

const loading = ref(false)
const errorMessage = ref('')
const problem = ref<AdminProblemDetail | null>(null)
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
  samples: SampleInput[]
  cpu_ms: number
  wall_ms: number
  memory_bytes: number
  output_bytes: number
  checker: Checker
  allowed_languages: string[]
  test_suite_id: string | null
}>({
  statement_md: '',
  samples: [],
  cpu_ms: 1000,
  wall_ms: 3000,
  memory_bytes: 268435456,
  output_bytes: 4194304,
  checker: 'tokens',
  allowed_languages: ['cpp17', 'python3'],
  test_suite_id: null,
})

const savingProblem = ref(false)
const savingVersion = ref(false)
const publishing = ref(false)
const uploading = ref(false)
const openingDraft = ref(false)
const archiving = ref(false)
let disposed = false
let lifecycle = 0
let loadSeq = 0

interface OperationScope {
  lifecycle: number
  routeName: typeof route.name
  userId: string | null
  session: number
  problemId: string
  versionId?: string
  loadSeq: number
}

function captureScope(versionId?: string): OperationScope {
  return {
    lifecycle,
    routeName: route.name,
    userId: store.user?.id ?? null,
    session: store.sessionGeneration,
    problemId: problemId.value,
    versionId,
    loadSeq,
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
      (scope.loadSeq === loadSeq &&
        scope.versionId === version.value?.id &&
        scope.problemId === version.value.problem_id))
  )
}
const uploadReport = ref<ValidationReport | null>(null)
const uploadError = ref('')
const testDataInput = ref<HTMLInputElement | null>(null)
const publishErrors = ref<{ code: string; message: string; path?: string | null }[]>([])
const activeTab = ref<'content' | 'package'>('content')
const showStatementPreview = ref(false)
const statementInput = useTemplateRef<InputInstance>('statementInput')

const isArchived = computed(() => problem.value?.status === 'archived')
const canEditDraft = computed(() => version.value?.status === 'draft' && !isArchived.value)
const writing = computed(() =>
  savingProblem.value || savingVersion.value || publishing.value ||
  uploading.value || openingDraft.value || archiving.value,
)
const previewSamples = computed(() => versionForm.samples.map((sample, index) => ({
  ...sample, ordinal: index + 1, explanation: sample.explanation ?? null,
})))
const sampleMarkerPlaced = computed(() => hasSampleMarker(versionForm.statement_md))

function resetPageState(): void {
  problem.value = null
  version.value = null
  loading.value = false
  errorMessage.value = ''
  savingProblem.value = false
  savingVersion.value = false
  publishing.value = false
  uploading.value = false
  openingDraft.value = false
  archiving.value = false
  uploadReport.value = null
  uploadError.value = ''
  publishErrors.value = []
  activeTab.value = 'content'
  showStatementPreview.value = false
  problemForm.title = ''
  problemForm.slug = ''
  problemForm.difficulty = 'easy'
  problemForm.visibility = 'private'
  problemForm.tagsText = ''
}

async function loadProblem(scope: OperationScope = captureScope(), preserveInfo = false): Promise<void> {
  if (!pageValid(scope) || !scope.problemId || scope.problemId === 'undefined') return
  const seq = ++loadSeq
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
    if (!preserveInfo) {
      problemForm.title = detail.title
      problemForm.slug = detail.slug
      problemForm.difficulty = detail.difficulty
      problemForm.visibility = detail.visibility
      problemForm.tagsText = detail.tags.map((tag) => tag.name).join(', ')
    }
    const target = detail.status === 'archived'
      ? detail.published_version ?? detail.draft_version
      : detail.draft_version ?? detail.published_version
    if (!target) {
      version.value = null
      return
    }
    const content = await adminGetVersion(target.id, { notifyUnauthorized: valid })
    if (!valid()) return
    if (content.id !== target.id || content.problem_id !== scope.problemId) {
      errorMessage.value = '题目内容与当前页面不匹配，请重试'
      return
    }
    fillVersion(content)
  } catch (error) {
    if (!valid()) return
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (valid()) loading.value = false
  }
}

function fillVersion(detail: AdminVersionDetail) {
  version.value = detail
  versionForm.statement_md = problemStatementSource(detail)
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
  uploadReport.value = null
  uploadError.value = ''
  publishErrors.value = []
}

function writeInScope<T>(scope: OperationScope, send: (csrf: string) => Promise<T>) {
  return store.write((csrf) => scopeValid(scope) ? send(csrf) : Promise.resolve(null))
}

async function saveProblem() {
  if (loading.value || writing.value || isArchived.value) return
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
    const updated = await writeInScope(scope, (csrf) => updateProblem(scope.problemId, body, csrf, {
      notifyUnauthorized: () => scopeValid(scope),
    }))
    if (!updated || !scopeValid(scope)) return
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

async function insertSampleMarker(): Promise<void> {
  const field = statementInput.value?.textarea
  if (!field || sampleMarkerPlaced.value) return
  const source = field.value
  const lineEnd = source.indexOf('\n', field.selectionStart)
  const offset = lineEnd === -1 ? source.length : lineEnd
  const before = source.slice(0, offset)
  const after = source.slice(offset)
  const prefix = before ? `${before}\n\n${SAMPLE_MARKER}` : SAMPLE_MARKER
  versionForm.statement_md = `${prefix}\n\n${after}`
  await nextTick()
  field.focus()
  field.setSelectionRange(prefix.length + 2, prefix.length + 2)
}

async function saveDraft(publishAfterSave: boolean) {
  const versionId = version.value?.id
  if (!versionId || !canEditDraft.value || loading.value || writing.value) return
  const scope = captureScope(versionId)
  const body = {
    statement_md: versionForm.statement_md,
    input_spec_md: '',
    output_spec_md: '',
    hint_md: null,
    samples: versionForm.samples.map((sample) => ({ ...sample })),
    limits: {
      cpu_ms: versionForm.cpu_ms,
      wall_ms: versionForm.wall_ms,
      memory_bytes: versionForm.memory_bytes,
      output_bytes: versionForm.output_bytes,
    },
    checker: versionForm.checker,
    allowed_languages: [...versionForm.allowed_languages],
  }
  savingVersion.value = !publishAfterSave
  publishing.value = publishAfterSave
  publishErrors.value = []
  try {
    const options = { notifyUnauthorized: () => scopeValid(scope) }
    const detail = await writeInScope(scope, (csrf) => updateVersion(versionId, body, csrf, options))
    if (!detail || !scopeValid(scope)) return
    fillVersion(detail)
    if (!publishAfterSave) {
      ElMessage.success('草稿已保存')
      return
    }
    await writeInScope(scope, (csrf) => publishVersion(versionId, csrf, options))
    if (!scopeValid(scope)) return
    ElMessage.success(problem.value?.published_version ? '更新已发布' : '题目已发布')
    await loadProblem(scope, true)
  } catch (error) {
    if (!scopeValid(scope)) return
    if (publishAfterSave && error instanceof ApiError && error.code === 'VALIDATION_ERROR') {
      const details = error.details as { errors?: typeof publishErrors.value } | null
      publishErrors.value = details?.errors ?? []
      ElMessage.error('发布前校验未通过')
    } else {
      ElMessage.error(error instanceof ApiError ? error.message : publishAfterSave ? '发布失败' : '保存失败')
    }
  } finally {
    if (scope.lifecycle === lifecycle) {
      savingVersion.value = false
      publishing.value = false
    }
  }
}

async function editProblem() {
  if (!problem.value || isArchived.value || canEditDraft.value || loading.value || writing.value) return
  const scope = captureScope()
  openingDraft.value = true
  try {
    await writeInScope(scope, (csrf) => createVersion(scope.problemId, null, csrf, {
      notifyUnauthorized: () => scopeValid(scope),
    }))
    if (!scopeValid(scope)) return
    await loadProblem(scope, true)
  } catch (error) {
    if (!scopeValid(scope)) return
    if (error instanceof ApiError && error.code === 'DRAFT_ALREADY_EXISTS') {
      await loadProblem(scope, true)
    } else {
      ElMessage.error(error instanceof ApiError ? error.message : '打开编辑失败')
    }
  } finally {
    if (scope.lifecycle === lifecycle) openingDraft.value = false
  }
}

async function onFileChange(event: Event) {
  const versionId = version.value?.id
  if (!versionId || !canEditDraft.value || loading.value || writing.value) return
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
    const result = await writeInScope(scope, (csrf) => uploadTestSuite(scope.problemId, file, csrf, options))
    if (!result || !scopeValid(scope)) return
    uploadReport.value = result.report
    const bound = await writeInScope(scope, (csrf) =>
      updateVersion(versionId, { test_suite_id: result.test_suite_id }, csrf, options),
    )
    if (!bound || !scopeValid(scope)) return
    version.value = bound
    versionForm.test_suite_id = bound.test_suite_id ?? null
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
  if (!problem.value || isArchived.value || loading.value || writing.value) return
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
    await writeInScope(scope, (csrf) => archiveProblem(scope.problemId, csrf, {
      notifyUnauthorized: () => scopeValid(scope),
    }))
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
    resetPageState()
    void loadProblem()
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  disposed = true
  lifecycle += 1
  loadSeq += 1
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
              {{ PROBLEM_STATUS_LABELS[problem.status] }}
            </el-tag>
          </h2>
          <p class="sub">
            {{ problem.slug }} · {{ problem.visibility === 'public' ? '公开' : '私有' }}
          </p>
        </div>
        <div class="actions">
          <el-button @click="router.push('/admin/problems')">返回列表</el-button>
          <el-button type="danger" plain :disabled="isArchived || loading || writing" @click="onArchive">归档</el-button>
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
            <el-button type="primary" :loading="savingProblem" :disabled="isArchived || loading || writing" @click="saveProblem">
              保存题目信息
            </el-button>
          </el-form-item>
        </el-form>
      </el-card>

      <el-card v-if="version" class="block" shadow="never">
        <template #header>
          <div class="block-head">
            <strong>{{ canEditDraft ? '题目内容（草稿）' : '题目内容' }}</strong>
            <div v-if="canEditDraft" class="actions">
              <el-button :loading="savingVersion" :disabled="loading || writing" @click="saveDraft(false)">
                保存草稿
              </el-button>
              <el-button type="primary" :loading="publishing" :disabled="loading || writing" @click="saveDraft(true)">
                {{ problem.published_version ? '发布更新' : '发布题目' }}
              </el-button>
            </div>
            <el-button v-else-if="!isArchived" type="primary" :loading="openingDraft" :disabled="loading || writing" @click="editProblem">
              编辑题目
            </el-button>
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

        <p v-if="canEditDraft && problem.published_version" class="draft-note">
          发布更新后，新的练习提交才会使用这份题面和测试数据。
        </p>

        <el-tabs v-model="activeTab">
          <el-tab-pane label="题面与设置" name="content">
            <el-form label-position="top" :disabled="!canEditDraft || loading || writing" @submit.prevent>
              <el-form-item label="题面（Markdown）">
                <div class="statement-field">
                  <div v-if="canEditDraft" class="statement-toolbar">
                    <el-button size="small" @click="showStatementPreview = !showStatementPreview">
                      {{ showStatementPreview ? '编辑正文' : '预览题面' }}
                    </el-button>
                    <el-button v-if="!showStatementPreview && versionForm.samples.length && !sampleMarkerPlaced"
                      size="small" @click="insertSampleMarker">插入样例位置</el-button>
                  </div>
                  <el-input v-if="canEditDraft && !showStatementPreview" ref="statementInput"
                    v-model="versionForm.statement_md" type="textarea" :rows="14" />
                  <ProblemStatement v-else class="preview" :markdown="versionForm.statement_md" :samples="previewSamples" />
                </div>
              </el-form-item>

              <el-form-item v-if="canEditDraft" label="样例">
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
                    <el-option label="tokens（按空白分隔比较）" value="tokens" />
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
            </el-form>

          </el-tab-pane>

          <el-tab-pane label="测试数据" name="package">
            <div class="upload-row">
              <input ref="testDataInput" type="file" accept=".zip" hidden :disabled="!canEditDraft || loading || writing" @change="onFileChange" />
              <el-button type="primary" :loading="uploading" :disabled="!canEditDraft || loading || writing" @click="testDataInput?.click()">
                上传测试数据 ZIP
              </el-button>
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
  flex-wrap: wrap;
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
  flex-wrap: wrap;
  gap: 8px;
}

.actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.block {
  margin-bottom: 16px;
}

.block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}

.draft-note {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 13px;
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

.statement-field { display: grid; gap: 10px; width: 100%; min-width: 0; }
.statement-toolbar { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.statement-toolbar .el-button + .el-button { margin-left: 0; }
.preview { padding: 14px; border: 1px solid var(--line); border-radius: var(--radius); }

.markdown :deep(pre) {
  background: #f6f7f9;
  padding: 12px;
  border-radius: 6px;
  overflow: auto;
}

.upload-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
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

@media (max-width: 600px) {
  .sample-fields,
  .grid {
    grid-template-columns: 1fr;
  }
}
</style>
