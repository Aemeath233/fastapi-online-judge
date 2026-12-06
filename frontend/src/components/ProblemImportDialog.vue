<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { ApiError } from '@/api/http'
import { importProblemPackage, type AdminProblemDetail } from '@/api/problems'
import OjIcon from '@/components/OjIcon.vue'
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
      上传 V2 整题 ZIP，校验通过后立即发布。支持在题面中用 <code>```input1</code>/<code>```output1</code> 或 <code>::sample[1]</code> 直接引用测试数据。
      <a href="/examples/problem-package-v2.zip" download>下载 V2 示例（含 AI 造题指南）</a>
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
        <span class="drop-emblem" aria-hidden="true">
          <OjIcon :name="pending ? 'clock' : 'sparkles'" :size="20" />
        </span>
        <strong>{{ pending ? '正在导入…' : '拖入 ZIP 或点击选择文件' }}</strong>
        <span class="drop-sub">可选多个文件，添加后立即上传</span>
      </button>
    </div>

    <p v-if="rows.length" class="summary" role="status">{{ summary }}</p>
    <ul v-if="rows.length" class="results" aria-label="导入结果">
      <li v-for="row in rows" :key="row.id" class="result-card oj-fade-up">
        <div class="result-heading">
          <span class="file-title">{{ row.name }}</span>
          <span class="status-pill" :class="[`status-pill--${row.status}`, { 'import-error': row.status === 'failed' }]">
            {{ row.problem?.visibility === 'private' ? '已发布 · 私有' : statusLabels[row.status] }}
          </span>
        </div>
        <div v-if="row.problem" class="result-details">
          <span class="slug-chip">编号 {{ row.problem.slug }}</span>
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
  font-size: 13px;
  line-height: 1.6;
}

.dropzone {
  width: 100%;
  display: grid;
  justify-items: center;
  gap: 8px;
  padding: 24px 16px;
  color: var(--ink);
  background: var(--subtle);
  border: 1.5px dashed var(--line-strong);
  border-radius: var(--radius);
  font: inherit;
  cursor: pointer;
  transition: border-color 0.18s var(--ease-out), background-color 0.18s var(--ease-out), box-shadow 0.18s var(--ease-out), transform 0.18s var(--ease-out);
}

.dropzone:not(:disabled):hover {
  border-color: var(--accent);
  background: var(--accent-soft);
  transform: translateY(-1px);
}

.dropzone.is-dragging {
  border-color: var(--accent);
  background: var(--accent-soft);
  box-shadow: 0 0 0 4px var(--accent-soft);
  transform: scale(1.01);
}

.dropzone:disabled {
  cursor: wait;
  opacity: 0.78;
}

.drop-emblem {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 42px;
  height: 42px;
  border-radius: 50%;
  background: var(--surface);
  border: 1px solid var(--line);
  color: var(--accent-strong);
  pointer-events: none;
  box-shadow: var(--shadow-xs);
}

.drop-sub {
  color: var(--muted);
  font-size: 12px;
  pointer-events: none;
}

.dropzone strong {
  font-size: 14px;
  pointer-events: none;
}

.results {
  max-height: min(42vh, 360px);
  overflow: auto;
  display: grid;
  gap: 8px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.result-card {
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface);
  overflow-wrap: anywhere;
}

.result-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}

.file-title {
  font-weight: 600;
  color: var(--ink);
}

.status-pill {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}

.status-pill--queued {
  background: var(--subtle);
  color: var(--muted);
}

.status-pill--uploading {
  background: var(--info-soft);
  color: var(--info);
}

.status-pill--imported {
  background: var(--easy-soft);
  color: var(--easy);
}

.status-pill--failed {
  background: var(--danger-soft);
  color: var(--danger);
}

.status-pill--unconfirmed {
  background: var(--warn-soft);
  color: var(--warn);
}

.result-details {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 12px;
  margin-top: 6px;
  color: var(--muted);
  font-size: 13px;
}

.slug-chip {
  padding: 1px 7px;
  border-radius: 4px;
  background: var(--subtle);
  font-family: var(--mono);
  font-size: 12px;
}

.result-details a {
  color: var(--accent-strong);
  text-decoration: none;
  font-weight: 500;
}

.result-details a:hover {
  text-decoration: underline;
}

.import-error {
  color: var(--danger);
}

.summary {
  margin: 14px 0 8px;
  color: var(--muted);
  font-size: 13px;
}

.failure-details p { margin: 6px 0 4px; font-size: 13px; }
.failure-details summary { cursor: pointer; margin-top: 6px; font-size: 13px; color: var(--ink-secondary); }
.issues { list-style: none; padding: 0; margin: 4px 0 0; display: grid; gap: 4px; }
.issues li { padding: 6px 10px; border-inline-start: 2px solid var(--danger); background: var(--danger-soft); border-radius: 0 var(--radius-sm) var(--radius-sm) 0; font-size: 12px; }
.issues code { display: block; font-size: .92em; font-weight: 600; color: var(--ink); font-family: var(--mono); }
</style>
