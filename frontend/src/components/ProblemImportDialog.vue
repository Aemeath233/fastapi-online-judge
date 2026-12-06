<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'

import { ApiError } from '@/api/http'
import { importProblemPackage, type AdminProblemDetail } from '@/api/problems'
import { useAuthStore } from '@/stores/auth'

type Row = {
  id: number
  name: string
  status: 'queued' | 'uploading' | 'imported' | 'failed'
  problem?: Pick<AdminProblemDetail, 'id' | 'title' | 'slug' | 'visibility'>
  error?: string
  issues?: Array<{ message: string; path?: string }>
}

const statusLabels: Record<Row['status'], string> = {
  queued: '排队中',
  uploading: '导入中',
  imported: '已公开',
  failed: '失败',
}

const open = defineModel<boolean>({ required: true })
const emit = defineEmits<{ imported: [] }>()
const auth = useAuthStore()
const input = ref<HTMLInputElement | null>(null)
const rows = ref<Row[]>([])
const pending = ref(false)
const dragging = ref(false)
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
        row.status = 'failed'
        row.error = cause instanceof ApiError ? cause.message : '网络错误，请重新选择此文件重试。'
        if (cause instanceof ApiError) {
          const report = cause.details as { errors?: Row['issues'] } | null
          row.issues = report?.errors?.slice(0, 12)
        }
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

    <ul v-if="rows.length" class="results" aria-label="导入结果" aria-live="polite">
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
        <div v-if="row.error" class="import-error">
          <div>{{ row.error }}</div>
          <ul v-if="row.issues?.length">
            <li v-for="(issue, index) in row.issues" :key="index">
              <code v-if="issue.path">{{ issue.path }} </code>{{ issue.message }}
            </li>
          </ul>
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
  display: grid;
  max-height: min(34vh, 280px);
  overflow: auto;
  padding: 0;
  margin: 14px 0 0;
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
</style>
