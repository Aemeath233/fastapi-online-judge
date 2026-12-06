<script setup lang="ts">
import { ElMessage, ElMessageBox, type InputInstance } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'

import { adminAttachmentPath, attachmentExtension, attachmentName, ATTACHMENT_EXTENSIONS, ATTACHMENT_IMAGES, readAttachment } from '@/api/attachments'
import { listFeaturedLists, type FeaturedListSummary } from '@/api/featuredLists'
import { ApiError } from '@/api/http'
import { formatInlineSampleSnippet, inspectStatementSamples, nextSampleNumber } from '@/api/markdown'
import {
  DIFFICULTY_LABELS,
  PROBLEM_STATUS_LABELS,
  adminGetProblem,
  adminGetVersion,
  archiveProblem,
  publishProblemEdit,
  uploadTestSuite,
  type AdminProblemDetail,
  type AdminVersionDetail,
  type Checker,
  type Difficulty,
  type PublishProblemEditRequest,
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
  featuredListIds: string[]
}>({ title: '', slug: '', difficulty: 'easy', visibility: 'private', tagsText: '', featuredListIds: [] })

const versionForm = reactive<{
  statement_md: string
  cpu_ms: number
  wall_ms: number
  memory_bytes: number
  output_bytes: number
  checker: Checker
  test_suite_id: string | null
}>({
  statement_md: '',
  cpu_ms: 1000,
  wall_ms: 3000,
  memory_bytes: 268435456,
  output_bytes: 4194304,
  checker: 'tokens',
  test_suite_id: null,
})

const publishing = ref(false)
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
const featuredLists = shallowRef<FeaturedListSummary[] | null>(null)
const featuredError = ref('')
const featuredLoading = ref(false)
const uploadError = ref('')
const testDataInput = ref<HTMLInputElement | null>(null)
const attachmentInput = ref<HTMLInputElement | null>(null)
const attachmentError = ref('')
const attachmentReading = ref(false)
const removedAttachments = ref<string[]>([])
const stagedAttachments = shallowRef<{ filename: string; size: number; is_image: boolean; content_base64: string }[]>([])
const acceptAttachments = ATTACHMENT_EXTENSIONS.map((extension) => `.${extension}`).join(',')
const maxAttachmentFile = 5 * 1024 * 1024
const maxAttachmentTotal = 15 * 1024 * 1024
const publishErrors = ref<{ code: string; message: string; path?: string | null }[]>([])
const activeTab = ref<'content' | 'settings' | 'package'>('content')
const selectedFile = ref<File | null>(null)
const showStatementPreview = ref(false)
const statementInput = useTemplateRef<InputInstance>('statementInput')

const isArchived = computed(() => problem.value?.status === 'archived')
const canEdit = computed(() => Boolean(version.value) && !isArchived.value)
const writing = computed(() => publishing.value || archiving.value)
const busy = computed(() => writing.value || attachmentReading.value)
const existingAttachments = computed(() => (version.value?.attachments ?? []).filter(({ filename }) =>
  !removedAttachments.value.includes(filename)))
const attachmentRows = computed(() => [...existingAttachments.value, ...stagedAttachments.value])
const layout = computed(() => inspectStatementSamples(versionForm.statement_md, version.value?.samples ?? []))
const previewSamples = computed(() => layout.value.samples.length ? layout.value.samples : version.value?.samples ?? [])
const layoutError = computed(() => layout.value.error)
const initialProblemForm = ref('')
const initialVersionForm = ref('')
const formChanged = computed(() => canEdit.value && (
  selectedFile.value !== null ||
  attachmentReading.value || stagedAttachments.value.length > 0 || removedAttachments.value.length > 0 ||
  JSON.stringify(problemForm) !== initialProblemForm.value ||
  JSON.stringify(versionForm) !== initialVersionForm.value
))
const canPublish = computed(() => canEdit.value && (formChanged.value || version.value?.status === 'draft'))

function mayLeave(): boolean {
  return !formChanged.value || window.confirm('离开后将丢弃本次修改。确定离开？')
}

function guardUnload(event: BeforeUnloadEvent): void {
  if (!formChanged.value) return
  event.preventDefault()
  event.returnValue = ''
}

onBeforeRouteLeave(mayLeave)
onBeforeRouteUpdate((to, from) => to.params.id === from.params.id || mayLeave())
onMounted(() => window.addEventListener('beforeunload', guardUnload))

function resetPageState(): void {
  problem.value = null
  version.value = null
  initialProblemForm.value = ''
  initialVersionForm.value = ''
  selectedFile.value = null
  resetAttachments()
  featuredLists.value = null
  featuredError.value = ''
  featuredLoading.value = false
  loading.value = false
  errorMessage.value = ''
  publishing.value = false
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
  problemForm.featuredListIds = []
}

async function loadProblem(scope: OperationScope = captureScope()): Promise<void> {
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
    fillProblem(detail)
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

function fillProblem(detail: AdminProblemDetail) {
  problem.value = detail
  problemForm.title = detail.title
  problemForm.slug = detail.slug
  problemForm.difficulty = detail.difficulty
  problemForm.visibility = detail.visibility
  problemForm.tagsText = detail.tags.map((tag) => tag.name).join(', ')
  problemForm.featuredListIds = [...(detail.featured_list_ids ?? [])]
  initialProblemForm.value = JSON.stringify(problemForm)
}

function fillVersion(detail: AdminVersionDetail) {
  version.value = detail
  versionForm.statement_md = detail.statement_md
  versionForm.cpu_ms = detail.limits.cpu_ms
  versionForm.wall_ms = detail.limits.wall_ms
  versionForm.memory_bytes = detail.limits.memory_bytes
  versionForm.output_bytes = detail.limits.output_bytes
  versionForm.checker = detail.checker
  versionForm.test_suite_id = detail.test_suite_id ?? null
  initialVersionForm.value = JSON.stringify(versionForm)
  selectedFile.value = null
  resetAttachments()
  uploadReport.value = null
  uploadError.value = ''
  publishErrors.value = []
}

function writeInScope<T>(scope: OperationScope, send: (csrf: string) => Promise<T>) {
  return store.write((csrf) => scopeValid(scope) ? send(csrf) : Promise.resolve(null))
}

function discardChanges(): void {
  if (!problem.value || !version.value || busy.value) return
  if (!window.confirm('确定丢弃本次修改？')) return
  fillProblem(problem.value)
  fillVersion(version.value)
}

async function loadFeaturedLists() {
  if (featuredLoading.value || featuredLists.value !== null || !canEdit.value) return
  const scope = captureScope()
  const valid = () => scopeValid(scope)
  featuredLoading.value = true
  featuredError.value = ''
  try {
    const result = await listFeaturedLists({ notifyUnauthorized: valid }, true)
    if (valid()) featuredLists.value = result.items
  } catch (cause) {
    if (valid()) featuredError.value = cause instanceof ApiError ? cause.message : '读取精选题单失败'
  } finally {
    if (valid()) featuredLoading.value = false
  }
}

function resetAttachments() {
  removedAttachments.value = []
  stagedAttachments.value = []
  attachmentReading.value = false
  attachmentError.value = ''
}

async function onAttachmentChange(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (!files.length || !canEdit.value || loading.value || busy.value) return
  const scope = captureScope(version.value?.id)
  attachmentError.value = ''
  const names = [...attachmentRows.value.map((file) => file.filename), ...files.map((file) => file.name)]
  if (names.length > 10 || new Set(names.map((name) => name.toLowerCase())).size !== names.length) {
    attachmentError.value = '一道题最多 10 个附件，文件名不能重复。'
    return
  }
  for (const file of files) {
    if (!attachmentName(file.name) || !ATTACHMENT_EXTENSIONS.includes(attachmentExtension(file.name))) {
      attachmentError.value = `${file.name} 的文件名或格式无效。请使用英文文件名及支持的后缀。`
      return
    }
    if (!file.size || file.size > maxAttachmentFile) {
      attachmentError.value = `${file.name} 必须非空且不超过 5 MiB。`
      return
    }
  }
  const total = [...attachmentRows.value, ...files].reduce((size, file) => size + file.size, 0)
  if (total > maxAttachmentTotal) {
    attachmentError.value = '附件合计不能超过 15 MiB。'
    return
  }
  attachmentReading.value = true
  try {
    const staged = await Promise.all(files.map(async (file) => ({
      filename: file.name,
      size: file.size,
      is_image: Boolean(ATTACHMENT_IMAGES[attachmentExtension(file.name)]),
      content_base64: await readAttachment(file),
    })))
    if (scopeValid(scope)) stagedAttachments.value = [...stagedAttachments.value, ...staged]
  } catch (cause) {
    if (scopeValid(scope)) attachmentError.value = cause instanceof Error ? cause.message : '读取附件失败'
  } finally {
    if (scopeValid(scope)) attachmentReading.value = false
  }
}

function removeAttachment(filename: string) {
  if (!canEdit.value || busy.value) return
  if (stagedAttachments.value.some((file) => file.filename === filename)) {
    stagedAttachments.value = stagedAttachments.value.filter((file) => file.filename !== filename)
  } else {
    removedAttachments.value = [...removedAttachments.value, filename]
  }
  attachmentError.value = ''
}

function previewAttachment(filename: string): string | undefined {
  const added = stagedAttachments.value.find((file) => file.filename === filename)
  if (added?.is_image) {
    return `data:${ATTACHMENT_IMAGES[attachmentExtension(filename)]};base64,${added.content_base64}`
  }
  if (version.value && existingAttachments.value.some((file) => file.filename === filename)) {
    return `${adminAttachmentPath(version.value.id)}/${encodeURIComponent(filename)}`
  }
}

async function insertAttachment(filename: string, image: boolean) {
  if (busy.value) return
  showStatementPreview.value = false
  await nextTick()
  const field = statementInput.value?.textarea
  if (!field || !canEdit.value) return
  const text = `${image ? '!' : ''}[${filename}](attachment:${filename})`
  const { selectionStart: start, selectionEnd: end, value } = field
  versionForm.statement_md = value.slice(0, start) + text + value.slice(end)
  await nextTick()
  field.focus()
  field.setSelectionRange(start + text.length, start + text.length)
}

async function insertTextAtLine(snippet: string, cursorOffset?: number): Promise<void> {
  const field = statementInput.value?.textarea
  if (!field) return
  const source = field.value
  const lineEnd = source.indexOf('\n', field.selectionStart)
  const offset = lineEnd === -1 ? source.length : lineEnd
  const before = source.slice(0, offset)
  const after = source.slice(offset)
  const prefix = before ? before + '\n\n' : ''
  versionForm.statement_md = prefix + snippet + (after ? '\n\n' + after : '\n')
  await nextTick()
  const pos = prefix.length + (cursorOffset ?? snippet.length)
  field.focus()
  field.setSelectionRange(pos, pos)
}

async function insertSample(): Promise<void> {
  const ordinal = nextSampleNumber(versionForm.statement_md)
  const sample = formatInlineSampleSnippet(ordinal)
  await insertTextAtLine(sample, sample.indexOf('\n') + 1)
}

async function insertSampleRef(): Promise<void> {
  const snippet = '::sample[1 示例标题]'
  await insertTextAtLine(snippet, snippet.indexOf('[') + 1)
}

async function publish() {
  const base = version.value
  if (!base || !canPublish.value || loading.value || busy.value) return
  const checked = inspectStatementSamples(versionForm.statement_md, base.samples ?? [], {
    requireResolvedRefs: !selectedFile.value,
  })
  const blockingError = layoutError.value || checked.error
  if (blockingError) {
    activeTab.value = 'content'
    ElMessage.error(blockingError)
    return
  }
  const scope = captureScope(base.id)
  const body: PublishProblemEditRequest = {
    base_version_id: base.id,
    base_version_status: base.status,
    ...(JSON.stringify(problemForm.featuredListIds) === JSON.stringify(problem.value?.featured_list_ids ?? [])
      ? {} : { featured_list_ids: [...problemForm.featuredListIds] }),
    ...(removedAttachments.value.length || stagedAttachments.value.length ? {
      attachments: {
        remove: [...removedAttachments.value],
        add: stagedAttachments.value.map(({ filename, content_base64 }) => ({ filename, content_base64 })),
      },
    } : {}),
    problem: {
      title: problemForm.title.trim(),
      slug: problemForm.slug.trim(),
      difficulty: problemForm.difficulty,
      visibility: problemForm.visibility,
      tags: problemForm.tagsText.split(/[,，]/).map((tag) => tag.trim()).filter(Boolean),
    },
    version: {
      statement_md: versionForm.statement_md,
      input_spec_md: '',
      output_spec_md: '',
      hint_md: null,
      ...(layout.value.samples.length ? {} : { samples: [] }),
      limits: {
        cpu_ms: versionForm.cpu_ms,
        wall_ms: versionForm.wall_ms,
        memory_bytes: versionForm.memory_bytes,
        output_bytes: versionForm.output_bytes,
      },
      checker: versionForm.checker,
      test_suite_id: versionForm.test_suite_id,
    },
  }
  const file = selectedFile.value
  publishing.value = true
  publishErrors.value = []
  uploadError.value = ''
  const options = { notifyUnauthorized: () => scopeValid(scope) }
  try {
    if (file) {
      const uploaded = await writeInScope(scope, (csrf) =>
        uploadTestSuite(scope.problemId, file, csrf, options),
      )
      if (!uploaded || !scopeValid(scope)) return
      uploadReport.value = uploaded.report
      versionForm.test_suite_id = uploaded.test_suite_id
      body.version.test_suite_id = uploaded.test_suite_id
      selectedFile.value = null
    }

    const result = await writeInScope(scope, (csrf) =>
      publishProblemEdit(scope.problemId, body, csrf, options),
    )
    if (!result || !scopeValid(scope)) return
    const isUpdate = Boolean(problem.value?.published_version)
    fillProblem(result.problem)
    fillVersion(result.version)
    ElMessage.success(isUpdate ? '更新已发布' : '题目已发布')
  } catch (error) {
    if (!scopeValid(scope)) return
    const details = error instanceof ApiError ? error.details as {
      errors?: typeof publishErrors.value
      fields?: { field: string; message: string }[]
    } | null : null
    if (file && selectedFile.value === file) {
      activeTab.value = 'package'
      uploadError.value = error instanceof ApiError ? error.message : '测试数据上传失败，请重试'
    }
    publishErrors.value = details?.errors ?? details?.fields?.map((field) => ({
      code: 'FIELD', path: field.field, message: field.message,
    })) ?? []
    ElMessage.error(error instanceof ApiError ? error.message : '发布失败，请重试')
  } finally {
    if (scope.lifecycle === lifecycle) publishing.value = false
  }
}

function onFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !canEdit.value || loading.value || writing.value) return
  selectedFile.value = file
  uploadError.value = ''
  uploadReport.value = null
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

watch([activeTab, canEdit], () => {
  if (activeTab.value === 'settings') void loadFeaturedLists()
})

onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', guardUnload)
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
          <template v-if="!isArchived">
            <el-button type="danger" text :disabled="loading || busy" @click="onArchive">归档</el-button>
            <el-button v-if="formChanged" :disabled="busy" @click="discardChanges">放弃修改</el-button>
            <el-button type="primary" :loading="publishing" :disabled="!canPublish || loading || busy" @click="publish">
              发布
            </el-button>
          </template>
        </div>
      </header>

      <el-alert
        v-if="isArchived"
        type="warning"
        :closable="false"
        title="题目已归档，仅保留查看与历史记录。"
        class="state"
      />

      <el-card v-if="version" class="block" shadow="never">
        <el-alert
          v-for="item in publishErrors"
          :key="`${item.code}-${item.path}`"
          type="error"
          :closable="false"
          class="error-item"
          :title="`${item.code}：${item.message}${item.path ? `（字段 ${item.path}）` : ''}`"
        />

        <el-tabs v-model="activeTab">
          <el-tab-pane label="题面" name="content">
            <el-form label-position="top" :disabled="!canEdit || loading || writing" @submit.prevent>
              <el-form-item label="标题">
                <el-input v-model="problemForm.title" />
              </el-form-item>
              <el-form-item label="题面（Markdown，支持 ```input1 / ```output1 与 ::sample[1]）">
                <div class="statement-field">
                  <div v-if="canEdit" class="statement-toolbar">
                    <el-button size="small" class="mobile-preview-toggle" @click="showStatementPreview = !showStatementPreview">
                      {{ showStatementPreview ? '编辑正文' : '预览题面' }}
                    </el-button>
                    <el-button v-if="!showStatementPreview" size="small" @click="insertSample">插入样例块</el-button>
                    <el-button v-if="!showStatementPreview" size="small" @click="insertSampleRef">插入文件引用</el-button>
                  </div>
                  <div class="statement-split" :class="{ 'is-preview-only': showStatementPreview || !canEdit }">
                    <el-input
                      v-if="canEdit"
                      ref="statementInput"
                      v-model="versionForm.statement_md"
                      type="textarea"
                      :rows="18"
                      class="statement-editor"
                      :class="{ 'is-hidden-mobile': showStatementPreview }"
                    />
                    <ProblemStatement
                      class="preview"
                      :class="{ 'is-hidden-mobile': canEdit && !showStatementPreview }"
                      :markdown="versionForm.statement_md"
                      :samples="previewSamples"
                      :attachment-url="previewAttachment"
                    />
                  </div>
                  <p v-if="layoutError" role="alert" class="state">{{ layoutError }}</p>
                </div>
              </el-form-item>
              <div class="attachment-heading">
                <h3>题面附件</h3>
                <input ref="attachmentInput" type="file" multiple :accept="acceptAttachments" hidden @change="onAttachmentChange" />
                <el-button v-if="canEdit" size="small" :loading="attachmentReading" :disabled="busy"
                  @click="attachmentInput?.click()">添加附件</el-button>
              </div>
              <p v-if="attachmentError" class="state" role="alert">{{ attachmentError }}</p>
              <ul v-if="attachmentRows.length" class="attachment-rows">
                <li v-for="file in attachmentRows" :key="file.filename">
                  <a v-if="existingAttachments.some(({ filename }) => filename === file.filename)"
                    :href="previewAttachment(file.filename)" :download="file.filename">{{ file.filename }}</a>
                  <span v-else>{{ file.filename }}</span>
                  <div v-if="canEdit" class="actions">
                    <el-button size="small" :disabled="busy" @click="insertAttachment(file.filename, file.is_image)">
                      {{ file.is_image ? '插入图片' : '插入链接' }}
                    </el-button>
                    <el-button size="small" text type="danger" :disabled="busy" @click="removeAttachment(file.filename)">移除</el-button>
                  </div>
                </li>
              </ul>
            </el-form>
          </el-tab-pane>

          <el-tab-pane label="设置" name="settings">
            <el-form label-position="top" :disabled="!canEdit || loading || writing" @submit.prevent>
              <div class="grid">
                <el-form-item label="题目编号">
                  <el-input v-model="problemForm.slug" />
                </el-form-item>
                <el-form-item label="难度">
                  <el-select v-model="problemForm.difficulty">
                    <el-option v-for="(label, value) in DIFFICULTY_LABELS" :key="value" :label="label" :value="value" />
                  </el-select>
                </el-form-item>
                <el-form-item label="标签">
                  <el-input v-model="problemForm.tagsText" placeholder="逗号分隔，例如：入门、模拟" />
                </el-form-item>
                <el-form-item label="可见性">
                  <el-radio-group v-model="problemForm.visibility">
                    <el-radio value="private">私有</el-radio>
                    <el-radio value="public">公开</el-radio>
                  </el-radio-group>
                </el-form-item>
                <el-form-item label="所属精选题单">
                  <el-select v-model="problemForm.featuredListIds" multiple filterable clearable
                    aria-label="所属精选题单" placeholder="选择题单" :multiple-limit="30"
                    :loading="featuredLoading" :disabled="featuredLists === null">
                    <el-option v-for="list in featuredLists ?? []" :key="list.id"
                      :label="`${list.name}（${list.id}）`" :value="list.id" />
                  </el-select>
                  <div class="featured-tools">
                    <router-link :to="{ name: 'admin-featured-lists' }">管理精选题单</router-link>
                    <span v-if="featuredError" role="alert">{{ featuredError }}</span>
                    <el-button v-if="featuredError" size="small" @click="loadFeaturedLists">重试</el-button>
                  </div>
                </el-form-item>
              </div>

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
                    <el-option label="float（浮点数容差 1e-6）" value="float" />
                    <el-option label="exact（逐字节）" value="exact" />
                  </el-select>
                </el-form-item>
              </div>
            </el-form>

          </el-tab-pane>

          <el-tab-pane label="测试数据" name="package">
            <div class="upload-row">
              <input ref="testDataInput" type="file" accept=".zip" hidden :disabled="!canEdit || loading || writing" @change="onFileChange" />
              <el-button v-if="canEdit" :disabled="loading || writing" @click="testDataInput?.click()">
                选择测试数据 ZIP
              </el-button>
              <span v-if="selectedFile" class="hint file-name">{{ selectedFile.name }} · 发布时上传</span>
            </div>

            <p class="bound">
              {{ versionForm.test_suite_id ? '已配置测试数据' : '尚未配置测试数据' }}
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
.attachment-heading, .attachment-rows li, .featured-tools {
  display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px;
}
.attachment-heading, .attachment-rows li { justify-content: space-between; }
.attachment-heading h3 { font-size: 1rem; margin: 0; }
.attachment-rows { list-style: none; padding: 0; margin: 10px 0 0; display: grid; gap: 6px; }
.attachment-rows li { padding: 8px 12px; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--subtle); overflow-wrap: anywhere; transition: border-color 0.16s var(--ease-out); }
.attachment-rows li:hover { border-color: var(--line-strong); }
.featured-tools { margin-top: 6px; font-size: 13px; }
.admin-detail {
  min-height: 240px;
}

.head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 16px;
  padding: 16px 20px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-xs);
}

.head h2 {
  margin: 0 0 6px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.status {
  font-weight: 500;
}

.sub {
  margin: 0;
  font-family: var(--mono);
  font-size: 13px;
  color: var(--muted);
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

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
}

.statement-field { display: grid; gap: 10px; width: 100%; min-width: 0; }
.statement-toolbar { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.statement-toolbar .el-button + .el-button { margin-left: 0; }
.statement-split {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 14px;
  align-items: stretch;
}
.statement-split.is-preview-only {
  grid-template-columns: minmax(0, 1fr);
}
.statement-editor :deep(textarea) {
  font-family: var(--mono);
  font-size: 13px;
  line-height: 1.65;
}
.preview {
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  max-height: 520px;
  overflow: auto;
}
.mobile-preview-toggle { display: none; }
@media (max-width: 960px) {
  .mobile-preview-toggle { display: inline-flex; }
  .statement-split { grid-template-columns: minmax(0, 1fr); }
  .is-hidden-mobile { display: none; }
}

.upload-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border: 1px dashed var(--line-strong);
  border-radius: var(--radius-sm);
  background: var(--subtle);
}

.hint {
  font-size: 13px;
  color: var(--muted);
}

.bound {
  margin: 12px 0;
  font-size: 13px;
  color: var(--ink-secondary);
}

.error-item {
  margin: 8px 0;
}

.report {
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--subtle);
  padding: 12px 14px;
  margin-top: 8px;
}

.report-meta {
  margin-left: 8px;
  font-size: 13px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.file-name {
  overflow-wrap: anywhere;
}

.report-list {
  margin: 8px 0 0;
  padding-left: 18px;
  font-size: 13px;
}

.report-list.errors li {
  color: var(--danger);
}

.report-list.warnings li {
  color: var(--warn);
}

.state {
  margin-bottom: 12px;
}

@media (max-width: 600px) {
  .grid {
    grid-template-columns: 1fr;
  }
}
</style>
