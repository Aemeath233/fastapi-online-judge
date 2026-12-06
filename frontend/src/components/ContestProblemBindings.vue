<script setup lang="ts">
/** 比赛题目绑定编辑器：创建与编辑共用（A12）。 */

import { ElMessage } from 'element-plus'
import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

import {
  adminListProblems,
  listVersions,
  type AdminProblemDetail,
  type AdminVersionSummary,
} from '@/api/problems'
import { ApiError } from '@/api/http'
import {
  newBindingRow,
  nextLabel,
  type ContestBindingRow,
} from '@/components/contestBindings'

interface VersionOption {
  id: string
  versionNo: number
  isCurrent: boolean
  publishedAt: string | null
  /** 绑定版本不在最新可用列表时的占位项 */
  fallback?: boolean
}

const props = withDefaults(
  defineProps<{
    modelValue: ContestBindingRow[]
    disabled?: boolean
  }>(),
  { disabled: false },
)

const emit = defineEmits<{ 'update:modelValue': [ContestBindingRow[]] }>()

const versions = reactive<Record<string, VersionOption[]>>({})
const versionLoading = reactive<Record<string, boolean>>({})
const versionError = reactive<Record<string, string>>({})
const versionSeq = new Map<string, number>()
let disposed = false

const pickerVisible = ref(false)
const pickerRowKey = ref<string | null>(null)
const pickerQuery = ref('')
const pickerPage = ref(1)
const pickerPageSize = 10
const pickerItems = ref<AdminProblemDetail[]>([])
const pickerTotal = ref(0)
const pickerLoading = ref(false)
const pickerError = ref('')
let pickerSeq = 0

function rowByKey(key: string): ContestBindingRow | undefined {
  return props.modelValue.find((row) => row.key === key)
}

function formatPublishedAt(value: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? ''
    : date.toLocaleString('zh-CN', { hour12: false })
}

function versionLabel(option: VersionOption): string {
  const parts = [option.fallback ? '已绑定' : `v${option.versionNo}`]
  if (option.isCurrent) parts.push('当前发布')
  const published = formatPublishedAt(option.publishedAt)
  if (published) parts.push(published)
  return parts.join(' · ')
}

function ensureVersions(row: ContestBindingRow, options: { preselect: boolean }): void {
  if (!row.problemId || props.disabled) return
  const key = row.key
  const problemId = row.problemId
  const seq = (versionSeq.get(key) ?? 0) + 1
  versionSeq.set(key, seq)
  versionLoading[key] = true
  versionError[key] = ''
  listVersions(problemId)
    .then((response) => {
      if (disposed || versionSeq.get(key) !== seq) return
      const target = rowByKey(key)
      if (!target || target.problemId !== problemId) return
      const usable: VersionOption[] = response.items
        .filter((item: AdminVersionSummary) => item.status === 'published' && item.test_suite_id)
        .map((item: AdminVersionSummary) => ({
          id: String(item.id),
          versionNo: item.version_no,
          isCurrent: item.is_current,
          publishedAt: item.published_at ?? null,
        }))
        .sort((left, right) => right.versionNo - left.versionNo)
      if (options.preselect && !target.versionId) {
        const preferred = usable.find((item) => item.isCurrent) ?? usable[0]
        if (preferred) {
          target.versionId = preferred.id
          target.versionNo = preferred.versionNo
        }
      }
      // 回填/刷新时保留原绑定：不在可用列表也补一个占位项供展示
      if (target.versionId && !usable.some((item) => item.id === target.versionId)) {
        usable.unshift({
          id: target.versionId,
          versionNo: target.versionNo ?? 0,
          isCurrent: false,
          publishedAt: null,
          fallback: true,
        })
      }
      versions[key] = usable
      if (usable.length === 0) {
        versionError[key] = '该题暂无已发布且测试集完整的版本'
      }
    })
    .catch((error: unknown) => {
      if (disposed || versionSeq.get(key) !== seq) return
      const target = rowByKey(key)
      if (!target || target.problemId !== problemId) return
      versionError[key] =
        error instanceof ApiError ? error.message : '版本加载失败，请稍后重试'
    })
    .finally(() => {
      if (disposed || versionSeq.get(key) !== seq) return
      versionLoading[key] = false
    })
}

function cancelRow(key: string): void {
  versionSeq.set(key, (versionSeq.get(key) ?? 0) + 1)
  delete versions[key]
  delete versionLoading[key]
  delete versionError[key]
}

function onVersionChange(row: ContestBindingRow): void {
  const option = (versions[row.key] ?? []).find((item) => item.id === row.versionId)
  row.versionNo = option?.versionNo
}

function addRow(): void {
  if (props.disabled || props.modelValue.length >= 30) return
  emit('update:modelValue', [
    ...props.modelValue,
    newBindingRow({ label: nextLabel(props.modelValue) }),
  ])
}

function removeRow(index: number): void {
  if (props.disabled || props.modelValue.length <= 1) return
  const row = props.modelValue[index]
  if (pickerRowKey.value === row.key) {
    pickerVisible.value = false
    pickerRowKey.value = null
  }
  cancelRow(row.key)
  emit(
    'update:modelValue',
    props.modelValue.filter((_, position) => position !== index),
  )
}

function moveRow(index: number, delta: number): void {
  const target = index + delta
  if (props.disabled || target < 0 || target >= props.modelValue.length) return
  const next = [...props.modelValue]
  const [row] = next.splice(index, 1)
  next.splice(target, 0, row)
  emit('update:modelValue', next)
}

function openPicker(row: ContestBindingRow): void {
  if (props.disabled) return
  pickerRowKey.value = row.key
  pickerQuery.value = ''
  pickerPage.value = 1
  pickerItems.value = []
  pickerTotal.value = 0
  pickerError.value = ''
  pickerVisible.value = true
  void loadPicker()
}

async function loadPicker(): Promise<void> {
  const seq = ++pickerSeq
  pickerLoading.value = true
  pickerError.value = ''
  try {
    const data = await adminListProblems({
      q: pickerQuery.value.trim() || undefined,
      status: 'published',
      page: pickerPage.value,
      page_size: pickerPageSize,
    })
    if (disposed || seq !== pickerSeq) return
    pickerItems.value = data.items
    pickerTotal.value = data.total
  } catch (error) {
    if (disposed || seq !== pickerSeq) return
    pickerError.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (disposed || seq !== pickerSeq) return
    pickerLoading.value = false
  }
}

function pickerSearch(): void {
  pickerPage.value = 1
  void loadPicker()
}

function onPickerPage(page: number): void {
  pickerPage.value = page
  void loadPicker()
}

function onPickerClosed(): void {
  pickerSeq += 1 // 关闭后作废在途查询
  pickerRowKey.value = null
  pickerItems.value = []
  pickerTotal.value = 0
  pickerLoading.value = false
}

function chooseProblem(problem: AdminProblemDetail): void {
  const key = pickerRowKey.value
  const row = key ? rowByKey(key) : undefined
  if (!row) {
    pickerVisible.value = false
    return
  }
  const nextProblemId = String(problem.id)
  if (nextProblemId === row.problemId) {
    // 重选同一题：保留既有历史版本，仅刷新展示信息
    row.title = problem.title
    row.slug = problem.slug
    pickerVisible.value = false
    if (versions[row.key] === undefined && !versionLoading[row.key]) {
      void ensureVersions(row, { preselect: false })
    }
    ElMessage.success(`已保留「${problem.title}」原有版本`)
    return
  }
  // 切换题目立即清除上一题版本，并作废旧版本响应
  cancelRow(row.key)
  row.problemId = nextProblemId
  row.title = problem.title
  row.slug = problem.slug
  row.versionId = ''
  row.versionNo = undefined
  pickerVisible.value = false
  ElMessage.success(`已选择「${problem.title}」`)
  void ensureVersions(row, { preselect: true })
}

onMounted(() => {
  for (const row of props.modelValue) {
    if (row.problemId) void ensureVersions(row, { preselect: !row.versionId })
  }
})

// 父级整批替换行（保存后回填、切换比赛）时，为新行加载版本；旧行响应由行键/题目校验丢弃
watch(
  () => props.modelValue.map((row) => `${row.key}:${row.problemId}`).join('|'),
  () => {
    const live = new Set(props.modelValue.map((row) => row.key))
    for (const key of Object.keys(versions)) {
      if (!live.has(key)) delete versions[key]
    }
    for (const key of Object.keys(versionLoading)) {
      if (!live.has(key)) delete versionLoading[key]
    }
    for (const key of Object.keys(versionError)) {
      if (!live.has(key)) delete versionError[key]
    }
    for (const key of Array.from(versionSeq.keys())) {
      if (!live.has(key)) versionSeq.delete(key)
    }
    for (const row of props.modelValue) {
      if (row.problemId && versions[row.key] === undefined && !versionLoading[row.key]) {
        void ensureVersions(row, { preselect: !row.versionId })
      }
    }
  },
)

onBeforeUnmount(() => {
  disposed = true
  pickerSeq += 1
  for (const key of versionSeq.keys()) {
    versionSeq.set(key, (versionSeq.get(key) ?? 0) + 1)
  }
})
</script>

<template>
  <div class="bindings">
    <div v-for="(row, index) in modelValue" :key="row.key" class="binding-row">
      <div class="binding-line">
        <el-input
          v-model="row.label"
          class="binding-label"
          maxlength="8"
          placeholder="标号"
          :disabled="disabled"
        />
        <div class="problem-cell">
          <template v-if="row.problemId">
            <span class="problem-title">{{ row.title || `题目 ${row.problemId}` }}</span>
            <span class="problem-slug">{{ row.slug || row.problemId }}</span>
          </template>
          <span v-else class="muted">未选择题目</span>
        </div>
        <el-button size="small" :disabled="disabled" @click="openPicker(row)">选择题目</el-button>
        <el-select
          v-model="row.versionId"
          class="binding-version"
          :placeholder="row.problemId ? '选择版本' : '先选择题目'"
          :disabled="disabled || !row.problemId"
          :loading="versionLoading[row.key]"
          @change="onVersionChange(row)"
          @visible-change="
            (open: boolean) => {
              if (open && !versions[row.key]) {
                void ensureVersions(row, { preselect: !row.versionId })
              }
            }
          "
        >
          <el-option
            v-for="option in versions[row.key] ?? []"
            :key="option.id"
            :label="versionLabel(option)"
            :value="option.id"
          />
        </el-select>
        <el-button-group class="binding-move">
          <el-button
            size="small"
            :disabled="disabled || index === 0"
            @click="moveRow(index, -1)"
          >
            上移
          </el-button>
          <el-button
            size="small"
            :disabled="disabled || index === modelValue.length - 1"
            @click="moveRow(index, 1)"
          >
            下移
          </el-button>
        </el-button-group>
        <el-button
          size="small"
          type="danger"
          plain
          :disabled="disabled || modelValue.length <= 1"
          @click="removeRow(index)"
        >
          删除
        </el-button>
      </div>
      <el-alert
        v-if="versionError[row.key]"
        type="warning"
        :closable="false"
        :title="versionError[row.key]"
        class="row-alert"
      >
        <el-button size="small" @click="ensureVersions(row, { preselect: !row.versionId })">
          重试
        </el-button>
      </el-alert>
    </div>

    <div class="binding-actions">
      <el-button size="small" :disabled="disabled || modelValue.length >= 30" @click="addRow">
        添加题目
      </el-button>
      <span class="muted">1–30 题；标号 1–8 位大写字母或数字且唯一</span>
    </div>

    <el-dialog
      v-model="pickerVisible"
      title="选择题目"
      width="760px"
      append-to-body
      @closed="onPickerClosed"
    >
      <div class="picker-filters">
        <el-input
          v-model="pickerQuery"
          placeholder="按标题或题目编号搜索"
          clearable
          class="picker-search"
          @keyup.enter="pickerSearch"
          @clear="pickerSearch"
        />
        <el-button type="primary" :loading="pickerLoading" @click="pickerSearch">搜索</el-button>
      </div>

      <el-alert v-if="pickerError" type="error" :closable="false" :title="pickerError">
        <el-button size="small" @click="loadPicker">重试</el-button>
      </el-alert>

      <el-table
        v-else
        v-loading="pickerLoading"
        :data="pickerItems"
        size="small"
        empty-text="没有匹配的已发布题目"
        class="oj-table"
      >
        <el-table-column prop="title" label="标题" min-width="180" />
        <el-table-column prop="slug" label="编号" min-width="140" />
        <el-table-column label="可见性" width="90">
          <template #default="{ row: problem }">
            {{ problem.visibility === 'private' ? '私有' : '公开' }}
          </template>
        </el-table-column>
        <el-table-column label="当前发布版本" width="120">
          <template #default="{ row: problem }">
            {{ problem.published_version ? `v${problem.published_version.version_no}` : '—' }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="90">
          <template #default="{ row: problem }">
            <el-button size="small" type="primary" @click="chooseProblem(problem)">
              选择
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="picker-pager">
        <el-pagination
          :current-page="pickerPage"
          :page-size="pickerPageSize"
          :total="pickerTotal"
          layout="total, prev, pager, next"
          @current-change="onPickerPage"
        />
      </div>
    </el-dialog>
  </div>
</template>

<style scoped>
.bindings {
  width: 100%;
}

.binding-row {
  padding: 10px 12px;
  margin-bottom: 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--subtle);
  transition: border-color 0.16s var(--ease-out), background-color 0.16s var(--ease-out);
}

.binding-row:hover {
  border-color: var(--line-strong);
}

.binding-line {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.binding-label {
  width: 84px;
}

.binding-label :deep(input) {
  font-family: var(--mono);
  font-weight: 600;
  text-align: center;
}

.problem-cell {
  display: flex;
  flex-direction: column;
  min-width: 220px;
  flex: 1;
}

.problem-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
}

.problem-slug,
.muted {
  font-size: 12px;
  color: var(--muted);
}

.problem-slug {
  font-family: var(--mono);
}

.binding-version {
  width: 240px;
}

.row-alert {
  margin-top: 6px;
}

.binding-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 10px;
}

.picker-filters {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.picker-search {
  flex: 1;
}

.picker-pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
</style>
