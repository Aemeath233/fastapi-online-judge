<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { ApiError } from '@/api/http'
import { importProblemPackage, type AdminProblemDetail } from '@/api/problems'
import { useAuthStore } from '@/stores/auth'

type Issue = { message: string; path?: string }

type Row = {
  id: number
  name: string
  status: 'queued' | 'uploading' | 'imported' | 'failed' | 'unconfirmed'
  problem?: Pick<AdminProblemDetail, 'id' | 'title' | 'slug' | 'visibility'>
  error?: string
  issues?: Issue[]
}

const statusLabels: Record<Row['status'], string> = {
  queued: '排队中',
  uploading: '导入中',
  imported: '已公开',
  failed: '失败',
  unconfirmed: '待确认',
}

const open = defineModel<boolean>({ required: true })
const emit = defineEmits<{ imported: [] }>()
const auth = useAuthStore()
const input = ref<HTMLInputElement | null>(null)
const rows = ref<Row[]>([])
const pending = ref(false)
const dragging = ref(false)
const summary = computed(() => {
  const total = { queued: 0, uploading: 0, imported: 0, failed: 0, unconfirmed: 0 }
  for (const row of rows.value) total[row.status] += 1
  const parts = [`已导入 ${total.imported} 个`, `失败 ${total.failed} 个`]
  if (total.unconfirmed) parts.push(`待确认 ${total.unconfirmed} 个`)
  if (pending.value) parts.push(`待完成 ${total.queued + total.uploading} 个`)
  return parts.join(' · ')
})
let generation = 0
let nextId = 0

watch(open, () => {
  generation += 1
  rows.value = []
  pending.value = false
  dragging.value = false
}, { flush: 'sync' })
watch(() => auth.sessionGeneration, () => { open.value = false }, { flush: 'sync' })
onBeforeUnmount(() => { generation += 1 })

function choose(event: Event): void {
  const picker = event.target as HTMLInputElement
  const files = Array.from(picker.files ?? [])
  picker.value = ''
  void upload(files)
}

function drop(event: DragEvent): void {
  dragging.value = false
  void upload(Array.from(event.dataTransfer?.files ?? []))
}

function importFailure(cause: unknown, file: File): Pick<Row, 'status' | 'error' | 'issues'> {
  if (!(cause instanceof ApiError) || cause.code === 'REQUEST_TIMEOUT' || cause.status >= 500 ||
    (cause.code === 'INVALID_RESPONSE' && cause.status < 400)) {
    return { status: 'unconfirmed', error: '未能确认导入结果。请先在题目列表确认是否已发布，再决定是否重传此 ZIP。' }
  }
  const report = cause.details as { errors?: Issue[]; fields?: { field: string; message: string }[] } | null
  if (Array.isArray(report?.errors) && report.errors.length) {
    return { status: 'failed', error: cause.message, issues: report.errors }
  }
  if (Array.isArray(report?.fields) && report.fields.length) {
    return {
      status: 'failed', error: cause.message,
      issues: report.fields.map(({ field, message }) => ({ path: field, message })),
    }
  }
  if (cause.status === 413) {
    return { status: 'failed', error: `这个 ZIP 有 ${file.size.toLocaleString('zh-CN')} 字节，超过站点上传限制。请缩小题包后重传。` }
  }
  return { status: 'failed', error: cause.message }
}

async function upload(files: File[]): Promise<void> {
  if (!files.length || pending.value || !open.value || !auth.isAdmin) return
  const scope = generation
  const actor = auth.user?.id
  const session = auth.sessionGeneration
  const current = () =>
    generation === scope && open.value && auth.isAdmin && auth.user?.id === actor &&
    auth.sessionGeneration === session

  const batch = files.map((file) => ({
    file,
    id: ++nextId,
    name: file.name,
    status: 'queued' as const,
  }))
  rows.value.push(...batch.map(({ id, name, status }) => ({ id, name, status })))
  const first = rows.value.length - batch.length
  pending.value = true
  let imported = false
  try {
    for (const [index, entry] of batch.entries()) {
      if (!current()) return
      const row = rows.value[first + index]
      if (!/\.zip$/i.test(entry.name)) {
        row.status = 'failed'
        row.error = '请选择 .zip 文件'
        continue
      }
      row.status = 'uploading'
      try {
        const result = await auth.write((csrf) => current()
          ? importProblemPackage(entry.file, csrf, { notifyUnauthorized: current })
          : Promise.resolve(null))
        if (!current() || !result) return
        const { id, title, slug, visibility } = result.problem
        row.problem = { id, title, slug, visibility }
        row.status = 'imported'
        imported = true
      } catch (cause) {
        if (!current()) return
        Object.assign(row, importFailure(cause, entry.file))
      }
    }
  } finally {
    if (scope === generation) pending.value = false
    if (imported && current()) emit('imported')
  }
}
</script>

<template>
  <el-dialog
    v-model="open"
    title="导入整题 ZIP"
    width="min(560px, calc(100% - 32px))"
    destroy-on-close
    :show-close="!pending"
    :close-on-click-modal="!pending"
    :close-on-press-escape="!pending"
  >
    <p class="description">
      校验通过后直接发布，默认公开。题包可包含题面附件和精选题单编号。
      <a href="/examples/problem-package-v1.zip" download>下载示例</a>
    </p>
    <input
      ref="input"
      type="file"
      accept=".zip,application/zip"
      multiple
      hidden
      :disabled="pending"
      @change="choose"
    />
    <div
      @dragover.prevent="dragging = !pending"
      @dragleave="dragging = false"
      @drop.prevent="drop"
    >
      <button
        type="button"
        class="dropzone"
        :class="{ 'is-dragging': dragging }"
        :disabled="pending"
        @click="input?.click()"
      >
        <strong>{{ pending ? '正在导入…' : '拖入 ZIP 或点击选择文件' }}</strong>
        <span>可选多个文件，添加后立即上传</span>
      </button>
    </div>

    <p v-if="rows.length" class="summary" role="status">{{ summary }}</p>
    <ul v-if="rows.length" class="results" aria-label="导入结果">
      <li v-for="row in rows" :key="row.id">
        <div class="result-heading">
          <span>{{ row.name }}</span>
          <span :class="{ 'import-error': row.status === 'failed' }">
            {{ row.problem?.visibility === 'private' ? '已发布 · 私有' : statusLabels[row.status] }}
          </span>
        </div>
        <div v-if="row.problem" class="result-details">
          <span>编号 {{ row.problem.slug }}</span>
          <router-link
            v-if="!pending"
            :to="{ name: 'admin-problem-detail', params: { id: row.problem.id } }"
          >
            编辑题目：{{ row.problem.title }}
          </router-link>
        </div>
        <div v-if="row.error" class="failure-details">
          <p class="import-error">{{ row.error }}</p>
          <ul v-if="row.issues?.length" class="issues">
            <li v-for="(issue, index) in row.issues.slice(0, 3)" :key="index">
              <code v-if="issue.path">{{ issue.path }}</code>
              <span>{{ issue.message }}</span>
            </li>
          </ul>
          <details v-if="row.issues && row.issues.length > 3">
            <summary>查看其余 {{ row.issues.length - 3 }} 处问题</summary>
            <ul class="issues">
              <li v-for="(issue, index) in row.issues.slice(3)" :key="index">
                <code v-if="issue.path">{{ issue.path }}</code>
                <span>{{ issue.message }}</span>
              </li>
            </ul>
          </details>
        </div>
      </li>
    </ul>

    <template #footer>
      <el-button :disabled="pending" @click="open = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.description {
  margin: 0 0 14px;
  color: var(--muted);
}

.dropzone {
  width: 100%;
  display: grid;
  justify-items: center;
  gap: 6px;
  padding: 20px 12px;
  color: var(--ink);
  background: var(--surface);
  border: 1px dashed var(--muted);
  border-radius: var(--radius);
  font: inherit;
  cursor: pointer;
}

.dropzone:not(:disabled):hover,
.dropzone.is-dragging {
  border-color: var(--accent);
  background: var(--subtle);
}

.dropzone:disabled {
  cursor: wait;
}

.dropzone span {
  color: var(--muted);
  pointer-events: none;
}

.dropzone strong {
  pointer-events: none;
}

.results {
  max-height: min(42vh, 360px);
  overflow: auto;
  padding: 0;
  margin: 0;
  list-style: none;
  border-top: 1px solid var(--line);
}

.results > li {
  padding: 8px 0;
  border-bottom: 1px solid var(--line);
  overflow-wrap: anywhere;
}

.result-heading {
  display: flex;
  justify-content: space-between;
  gap: 12px;
}

.result-heading > :last-child {
  flex-shrink: 0;
  color: var(--muted);
}

.result-details {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  color: var(--muted);
}

.import-error,
.result-heading > .import-error {
  color: var(--danger);
}

.summary { margin: 14px 0 6px; color: var(--muted); }
.failure-details p { margin: 4px 0; }
.failure-details summary { cursor: pointer; margin-top: 5px; }
.issues { list-style: none; padding: 0; margin: 4px 0 0; }
.issues li { padding: 5px 8px; border-inline-start: 2px solid var(--line); }
.issues code { display: block; font-size: .875em; font-weight: 600; color: var(--ink); }
</style>
