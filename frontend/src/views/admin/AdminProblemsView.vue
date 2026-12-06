<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import {
  DIFFICULTY_LABELS,
  PROBLEM_STATUS_LABELS,
  adminListProblems,
  createProblem,
  publishProblemBatch,
  updateProblemBatch,
  type AdminProblemDetail,
  type Difficulty,
  type ProblemBatchUpdateRequest,
  type ProblemBatchUpdateResponse,
  type ProblemStatus,
  type PublishProblemBatchRequest,
  type Visibility,
} from '@/api/problems'
import OjIcon from '@/components/OjIcon.vue'
import ProblemImportDialog from '@/components/ProblemImportDialog.vue'
import { useLatestRead } from '@/composables/latestRead'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const router = useRouter()

const loading = ref(false)
const errorMessage = ref('')
const items = ref<Awaited<ReturnType<typeof adminListProblems>>['items']>([])
const total = ref(0)
const listRead = useLatestRead()

const filters = reactive<{
  q: string
  status: ProblemStatus | null
  visibility: Visibility | null
  page: number
  pageSize: number
}>({ q: '', status: null, visibility: null, page: 1, pageSize: 20 })
const appliedFilters = ref({ q: filters.q, status: filters.status, visibility: filters.visibility })

const batchLimit = 100
type BatchAction = 'publish' | ProblemBatchUpdateRequest['action']
const batchLabels: Record<BatchAction, string> = {
  publish: '发布',
  public: '设为公开',
  private: '设为私有',
  archive: '删除',
}
interface Target {
  problem_id: string
  title: string
  status: 'draft' | 'published'
  version_id: string | null
}
const selected = ref(new Map<string, Target>())
const batchVisible = ref(false)
const batchPending = ref(false)
const batchTargets = ref<Target[]>([])
const batchAction = ref<BatchAction>('publish')
const batchVisibility = ref<PublishProblemBatchRequest['visibility']>('keep')
const batchResult = ref<ProblemBatchUpdateResponse | null>(null)
const batchError = ref('')
const eligibleOnPage = computed(() => items.value.filter((row) => row.status !== 'archived'))
const selectedOnPage = computed(
  () => eligibleOnPage.value.filter((row) => selected.value.has(row.id)).length,
)
const allOnPage = computed(
  () => selectedOnPage.value > 0 && selectedOnPage.value === eligibleOnPage.value.length,
)
const publishTargets = computed(() => [...selected.value.values()].filter(
  (target) => target.status === 'draft' && target.version_id !== null,
))
const batchFailures = computed(() => batchResult.value?.items.filter((item) => item.error) ?? [])
const batchSuccesses = computed(
  () => (batchResult.value?.items.length ?? 0) - batchFailures.value.length,
)
let active = true

function selectableTarget(row: AdminProblemDetail): Target | undefined {
  if (row.status === 'archived') return
  return {
    problem_id: row.id,
    title: row.title,
    status: row.status,
    version_id: row.draft_version?.id ?? null,
  }
}

function setSelected(row: AdminProblemDetail, checked: boolean) {
  const target = selectableTarget(row)
  if (!target || loading.value || batchPending.value) return
  if (!checked) selected.value.delete(row.id)
  else if (selected.value.size < batchLimit) selected.value.set(row.id, target)
}

function selectPage(checked: boolean) {
  const select = checked && selected.value.size < batchLimit
  for (const row of eligibleOnPage.value) setSelected(row, select)
}

function openBatch(action: BatchAction) {
  if (!selected.value.size || batchPending.value || loading.value) return
  const targets = action === 'publish' ? publishTargets.value : [...selected.value.values()]
  if (!targets.length) return
  batchTargets.value = targets
  batchAction.value = action
  batchVisibility.value = 'keep'
  batchResult.value = null
  batchError.value = ''
  batchVisible.value = true
}

function batchFailureMessage(error: ProblemBatchUpdateResponse['items'][number]['error']) {
  const details = error?.details as { errors?: Array<{ message: string }> } | null
  return details?.errors?.[0]?.message ?? error?.message
}

async function submitBatch() {
  if (!store.isAdmin || !batchVisible.value || batchPending.value || batchResult.value || batchError.value) return
  const sessionGeneration = store.sessionGeneration
  const actor = store.user?.id
  const current = () =>
    active && batchVisible.value && store.isAdmin && store.user?.id === actor &&
    store.sessionGeneration === sessionGeneration
  const action = batchAction.value
  const targets = batchTargets.value
  const visibility = batchVisibility.value
  batchPending.value = true
  try {
    const result = await store.write<ProblemBatchUpdateResponse | null>((csrf) => {
      if (!current()) return Promise.resolve(null)
      const options = { notifyUnauthorized: current }
      if (action === 'publish') {
        return publishProblemBatch({
          items: targets.flatMap(({ problem_id, version_id }) => version_id ? [{ problem_id, version_id }] : []),
          visibility,
        }, csrf, options)
      }
      return updateProblemBatch({ action, problem_ids: targets.map(({ problem_id }) => problem_id) }, csrf, options)
    })
    if (!current() || !result) return
    batchResult.value = result
    for (const item of result.items) {
      if (!item.error) selected.value.delete(item.problem_id)
    }
    await load()
  } catch (error) {
    if (!current()) return
    batchError.value = error instanceof ApiError && error.status < 500
      ? error.message
      : '未收到完整操作结果，请核对列表后再试。'
    await load()
  } finally {
    if (active && store.sessionGeneration === sessionGeneration) batchPending.value = false
  }
}

watch(() => [store.sessionGeneration, store.user?.id, store.isAdmin], () => {
  listRead.cancel()
  items.value = []
  total.value = 0
  selected.value.clear()
  batchVisible.value = false
  batchPending.value = false
  dialogVisible.value = false
  submitting.value = false
  loading.value = false
  if (store.isAdmin) void load()
}, { flush: 'sync' })
onBeforeUnmount(() => {
  active = false
  listRead.cancel()
})

const dialogVisible = ref(false)
const importVisible = ref(false)
const submitting = ref(false)
const formError = ref('')
const form = reactive<{
  title: string
  slug: string
  difficulty: Difficulty
  visibility: Visibility
  tags: string[]
}>({ title: '', slug: '', difficulty: 'easy', visibility: 'private', tags: [] })

const tagNames = ref<string[]>([])
const newTag = ref('')

async function load() {
  const generation = store.sessionGeneration
  const { current, options } = listRead.begin(() => active && generation === store.sessionGeneration)
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await adminListProblems({
      ...appliedFilters.value,
      include_archived: false,
      page: filters.page,
      page_size: filters.pageSize,
    }, options)
    if (!current()) return
    const lastPage = Math.max(1, Math.ceil(data.total / filters.pageSize))
    if (filters.page > lastPage) {
      filters.page = lastPage
      await load()
      return
    }
    items.value = data.items
    total.value = data.total
    for (const row of data.items) {
      const previous = selected.value.get(row.id)
      if (!previous) continue
      const target = selectableTarget(row)
      if (!target || (previous.status === 'draft' && target.status === 'draft' &&
        previous.version_id !== target.version_id)) {
        selected.value.delete(row.id)
      } else {
        selected.value.set(row.id, target)
      }
    }
  } catch (error) {
    if (!current()) return
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (current()) loading.value = false
  }
}

function search() {
  const next = { q: filters.q.trim(), status: filters.status, visibility: filters.visibility }
  if (next.q !== appliedFilters.value.q || next.status !== appliedFilters.value.status ||
    next.visibility !== appliedFilters.value.visibility) {
    selected.value.clear()
  }
  appliedFilters.value = next
  filters.page = 1
  void load()
}

function openCreate() {
  form.title = ''
  form.slug = ''
  form.difficulty = 'easy'
  form.visibility = 'private'
  tagNames.value = []
  newTag.value = ''
  formError.value = ''
  dialogVisible.value = true
}

function addTag() {
  const name = newTag.value.trim()
  if (!name) return
  if (!tagNames.value.includes(name)) tagNames.value.push(name)
  newTag.value = ''
}

function removeTag(name: string) {
  tagNames.value = tagNames.value.filter((item) => item !== name)
}

async function submitCreate() {
  if (submitting.value) return
  formError.value = ''
  if (!form.title.trim()) {
    formError.value = '标题不能为空'
    return
  }
  if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(form.slug)) {
    formError.value = 'slug 须为 1-64 位小写字母/数字/连字符，且以字母或数字开头'
    return
  }
  const session = store.sessionGeneration
  const actor = store.user?.id
  const current = () => active && dialogVisible.value && store.isAdmin &&
    store.sessionGeneration === session && store.user?.id === actor
  const body = {
    title: form.title.trim(),
    slug: form.slug.trim(),
    difficulty: form.difficulty,
    visibility: form.visibility,
    tags: [...tagNames.value],
  }
  submitting.value = true
  try {
    const created = await store.write((csrf) => current()
      ? createProblem(body, csrf, { notifyUnauthorized: current })
      : Promise.resolve(null))
    if (!created || !current()) return
    submitting.value = false
    ElMessage.success('题目已创建（已生成 v1 草稿）')
    dialogVisible.value = false
    await router.push(`/admin/problems/${created.id}`)
  } catch (error) {
    if (current()) formError.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (active && store.sessionGeneration === session) submitting.value = false
  }
}

function onPageChange(page: number) {
  if (page === filters.page) return
  filters.page = page
  void load()
}

function onSizeChange(size: number) {
  filters.pageSize = size
  filters.page = 1
  void load()
}

onMounted(load)
</script>

<template>
  <section class="admin-problems oj-fade-up">
    <header class="head">
      <div class="head-title">
        <h2><OjIcon name="book" :size="20" />题目管理</h2>
        <p class="meta">管理公开与私有题库、版本草稿及批量发布。</p>
      </div>
      <div class="head-actions">
        <el-button class="oj-pressable" @click="importVisible = true">导入整题 ZIP</el-button>
        <el-button type="primary" class="oj-pressable" @click="openCreate">新建题目</el-button>
      </div>
    </header>
    <ProblemImportDialog v-model="importVisible" @imported="load" />

    <div class="filter-panel">
      <div class="filters">
        <el-input
          v-model="filters.q"
          placeholder="搜索标题/编号"
          clearable
          class="search"
          @keyup.enter="search"
          @clear="search"
        />
        <el-select v-model="filters.status" placeholder="状态" clearable class="select">
          <el-option
            v-for="(label, value) in PROBLEM_STATUS_LABELS"
            :key="value"
            :label="label"
            :value="value"
          />
        </el-select>
        <el-select v-model="filters.visibility" placeholder="可见性" clearable class="select">
          <el-option label="公开" value="public" />
          <el-option label="私有" value="private" />
        </el-select>
        <el-button type="primary" class="oj-pressable" @click="search">搜索</el-button>
      </div>
    </div>

    <div class="batch-actions" :class="{ 'is-active': selected.size > 0 }">
      <el-button type="primary" plain :disabled="!publishTargets.length || loading || batchPending" @click="openBatch('publish')">
        批量发布
      </el-button>
      <el-button :disabled="!selected.size || loading || batchPending" @click="openBatch('public')">设为公开</el-button>
      <el-button :disabled="!selected.size || loading || batchPending" @click="openBatch('private')">设为私有</el-button>
      <el-button type="danger" plain :disabled="!selected.size || loading || batchPending" @click="openBatch('archive')">删除</el-button>
      <template v-if="selected.size">
        <span class="selection-count">已选 {{ selected.size }} 道题{{ selected.size === batchLimit ? '，已达单次上限' : '' }}</span>
        <el-button link :disabled="batchPending" @click="selected.clear()">清空选择</el-button>
      </template>
    </div>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    >
      <el-button size="small" @click="load">重试</el-button>
    </el-alert>

    <el-table
      v-else
      v-loading="loading"
      :data="items"
      row-key="id"
      empty-text="暂无题目"
      class="table oj-table"
      @row-click="(row: AdminProblemDetail) => router.push(`/admin/problems/${row.id}`)"
    >
      <el-table-column width="48" align="center">
        <template #header>
          <el-checkbox
            aria-label="全选本页题目"
            :model-value="allOnPage"
            :indeterminate="selectedOnPage > 0 && !allOnPage"
            :disabled="!eligibleOnPage.length || loading || batchPending || (!selectedOnPage && selected.size === batchLimit)"
            @change="(checked: unknown) => selectPage(checked === true)"
          />
        </template>
        <template #default="{ row }">
          <div v-if="row.status !== 'archived'" @click.stop>
            <el-checkbox
              :aria-label="`选择 ${row.title}`"
              :model-value="selected.has(row.id)"
              :disabled="loading || batchPending || (!selected.has(row.id) && selected.size === batchLimit)"
              @change="(checked: unknown) => setSelected(row, checked === true)"
            />
          </div>
        </template>
      </el-table-column>
      <el-table-column prop="id" label="ID" width="80" />
      <el-table-column label="编号" width="160">
        <template #default="{ row }">
          <span class="slug-cell">{{ row.slug }}</span>
        </template>
      </el-table-column>
      <el-table-column label="标题" min-width="200">
        <template #default="{ row }">
          <router-link :to="`/admin/problems/${row.id}`" class="title-link" @click.stop>{{ row.title }}</router-link>
        </template>
      </el-table-column>
      <el-table-column label="难度" width="90">
        <template #default="{ row }">
          <span class="diff-pill" :class="`diff-pill--${row.difficulty}`">
            {{ DIFFICULTY_LABELS[row.difficulty as Difficulty] }}
          </span>
        </template>
      </el-table-column>
      <el-table-column label="可见性" width="90">
        <template #default="{ row }">
          <span class="vis-pill" :class="row.visibility === 'public' ? 'vis-pill--public' : 'vis-pill--private'">
            {{ row.visibility === 'public' ? '公开' : '私有' }}
          </span>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag size="small" :type="row.status === 'published' ? 'success' : row.status === 'archived' ? 'danger' : 'info'">
            {{ PROBLEM_STATUS_LABELS[row.status as ProblemStatus] }}
          </el-tag>
        </template>
      </el-table-column>
    </el-table>

    <div v-if="!errorMessage" class="pager">
      <el-pagination
        :current-page="filters.page"
        :page-size="filters.pageSize"
        :page-sizes="[20, 50, 100]"
        :total="total"
        layout="total, sizes, prev, pager, next"
        @current-change="onPageChange"
        @size-change="onSizeChange"
      />
    </div>

    <el-dialog
      v-model="batchVisible"
      :title="'批量' + batchLabels[batchAction]"
      width="min(520px, calc(100% - 32px))"
      :show-close="!batchPending"
      :close-on-click-modal="!batchPending"
      :close-on-press-escape="!batchPending"
    >
      <template v-if="batchResult">
        <p>成功 {{ batchSuccesses }} 道，失败 {{ batchFailures.length }} 道。</p>
        <ul v-if="batchFailures.length" class="batch-failures">
          <li v-for="item in batchFailures" :key="item.problem_id">
            <RouterLink :to="`/admin/problems/${item.problem_id}`">
              {{ batchTargets.find((target) => target.problem_id === item.problem_id)?.title ?? item.problem_id }}
            </RouterLink>
            <span>{{ batchFailureMessage(item.error) }}</span>
          </li>
        </ul>
      </template>
      <el-alert v-else-if="batchError" type="error" :closable="false" :title="batchError" />
      <template v-else-if="batchAction === 'publish'">
        <p>发布 {{ batchTargets.length }} 道选中的草稿。</p>
        <el-radio-group v-model="batchVisibility" aria-label="发布后的可见性" :disabled="batchPending">
          <el-radio value="keep">保留原可见性</el-radio>
          <el-radio value="public">全部公开</el-radio>
          <el-radio value="private">全部私有</el-radio>
        </el-radio-group>
        <p v-if="batchVisibility === 'public'">发布成功的题目会出现在公开题库。</p>
        <p v-else-if="batchVisibility === 'keep'">私有草稿发布后仍是私有题。</p>
      </template>
      <template v-else>
        <p>对选中的 {{ batchTargets.length }} 道题执行「{{ batchLabels[batchAction] }}」。</p>
        <p v-if="batchAction === 'archive'">删除会将题目归档。它们将从题库移除，历史提交和比赛记录继续保留，可在「已归档」筛选中查看。</p>
        <p v-else-if="batchTargets.some((target) => target.status === 'draft')">草稿会更新可见性设置，发布后生效。</p>
      </template>
      <template #footer>
        <el-button :disabled="batchPending" @click="batchVisible = false">
          {{ batchResult || batchError ? '关闭' : '取消' }}
        </el-button>
        <el-button
          v-if="!batchResult && !batchError"
          :type="batchAction === 'archive' ? 'danger' : 'primary'"
          :loading="batchPending"
          :disabled="batchPending"
          @click="submitBatch"
        >确认{{ batchLabels[batchAction] }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="dialogVisible" title="新建题目" width="560px">
      <el-form label-width="88px" @submit.prevent>
        <el-form-item label="标题" required>
          <el-input v-model="form.title" maxlength="120" placeholder="例如：A+B 问题" />
        </el-form-item>
        <el-form-item label="slug" required>
          <el-input v-model="form.slug" maxlength="64" placeholder="例如：a-plus-b" />
        </el-form-item>
        <el-form-item label="难度">
          <el-select v-model="form.difficulty">
            <el-option
              v-for="(label, value) in DIFFICULTY_LABELS"
              :key="value"
              :label="label"
              :value="value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="可见性">
          <el-radio-group v-model="form.visibility">
            <el-radio value="private">私有</el-radio>
            <el-radio value="public">公开</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="标签">
          <div class="tags-editor">
            <el-tag
              v-for="name in tagNames"
              :key="name"
              closable
              class="tag-item"
              @close="removeTag(name)"
            >
              {{ name }}
            </el-tag>
            <div class="tag-add">
              <el-input
                v-model="newTag"
                size="small"
                placeholder="输入标签后回车"
                @keyup.enter="addTag"
              />
              <el-button size="small" @click="addTag">添加</el-button>
            </div>
          </div>
        </el-form-item>
      </el-form>
      <el-alert v-if="formError" type="error" :closable="false" :title="formError" />
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" :disabled="submitting" @click="submitCreate">创建</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.admin-problems {
  padding-top: 8px;
}

.head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 16px;
}

.head-title h2 {
  margin: 0 0 4px;
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.meta {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
}

.head-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.head-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.filter-panel {
  padding: 14px 16px;
  margin-bottom: 12px;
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

.search {
  width: 240px;
}

.select {
  width: 130px;
}

.batch-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 14px;
  margin-bottom: 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  transition: border-color 0.18s var(--ease-out), background-color 0.18s var(--ease-out);
}

.batch-actions.is-active {
  border-color: color-mix(in srgb, var(--accent) 45%, transparent);
  background: var(--accent-soft);
}

.selection-count {
  padding: 2px 10px;
  border-radius: 999px;
  background: var(--surface);
  color: var(--accent-strong);
  font-size: 12px;
  font-weight: 600;
}

.batch-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.batch-failures {
  max-height: 280px;
  overflow: auto;
  padding-left: 20px;
}

.batch-failures li {
  margin-bottom: 8px;
}

.batch-failures span {
  display: block;
}

.table {
  cursor: pointer;
}

.slug-cell {
  font-family: var(--mono);
  font-size: 12.5px;
  color: var(--muted);
}

.title-link {
  color: var(--ink);
  font-weight: 500;
  text-decoration: none;
}

.title-link:hover {
  color: var(--accent-strong);
}

.diff-pill,
.vis-pill {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}

.diff-pill--easy { background: var(--easy-soft); color: var(--easy); }
.diff-pill--medium { background: var(--medium-soft); color: var(--medium); }
.diff-pill--hard { background: var(--hard-soft); color: var(--hard); }

.vis-pill--public { background: var(--accent-soft); color: var(--accent-strong); }
.vis-pill--private { background: var(--subtle); color: var(--muted); }

.state {
  margin-bottom: 12px;
}

.pager {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}

.tags-editor {
  width: 100%;
}

.tag-item {
  margin: 0 6px 6px 0;
}

.tag-add {
  display: flex;
  gap: 8px;
  margin-top: 4px;
}
</style>
