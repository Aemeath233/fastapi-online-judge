<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter, type LocationQuery } from 'vue-router'

import {
  DIFFICULTY_LABELS,
  getTags,
  listProblems,
  type Difficulty,
  type PracticeStatus,
  type ProblemListItem,
  type ProblemSort,
  type Tag,
} from '@/api/problems'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import { ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const PRACTICE_STATUS_LABELS: Record<PracticeStatus, string> = {
  solved: '已通过',
  attempted: '已尝试',
  unattempted: '未开始',
}

const PRACTICE_STATUS_TYPES: Record<PracticeStatus, 'success' | 'warning' | 'info'> = {
  solved: 'success',
  attempted: 'warning',
  unattempted: 'info',
}

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const isAuthenticated = computed(() => auth.isAuthenticated)

const loading = ref(false)
const errorMessage = ref('')
const items = ref<ProblemListItem[]>([])
const tags = ref<Tag[]>([])
const total = ref(0)
const sort = ref<ProblemSort | undefined>()
const sortKeys = new Set<ProblemSort>([
  'id_asc', 'id_desc', 'difficulty_asc', 'difficulty_desc', 'acceptance_asc', 'acceptance_desc',
])
const picking = ref(false)
const pickMessage = ref('')
let pickRequest: AbortController | undefined
function cancelPick() {
  pickRequest?.abort()
  pickRequest = undefined
  picking.value = false
  pickMessage.value = ''
}
async function pickProblem() {
  if (picking.value || applied.practiceStatus === 'solved') return
  const request = new AbortController()
  pickRequest = request
  picking.value = true
  pickMessage.value = ''
  try {
    const result = await listProblems({
      q: applied.q || undefined, difficulty: applied.difficulty, tag: applied.tag,
      practice_status: applied.practiceStatus, page_size: 1, pick: true,
    }, { notifyUnauthorized: false, signal: request.signal })
    if (request.signal.aborted) return
    const match = result.items[0]
    if (match) await router.push({ name: 'problem-detail', params: { slug: match.slug } })
    else pickMessage.value = '当前筛选下没有未通过的题目。'
  } catch {
    if (!request.signal.aborted) pickMessage.value = '暂时无法随机选题，请重试。'
  } finally {
    if (!request.signal.aborted) picking.value = false
  }
}
function toggleSort(key: 'id' | 'difficulty' | 'acceptance') {
  cancelPick()
  sort.value = sort.value === `${key}_asc` ? `${key}_desc`
    : sort.value === `${key}_desc` ? undefined : `${key}_asc`
  filters.page = 1
  persistQuery()
  void loadProblems()
}
function sortState(key: string) {
  return sort.value === `${key}_asc` ? 'ascending' : sort.value === `${key}_desc` ? 'descending' : 'none'
}
function toggleTag(tag: string) {
  filters.tag = applied.tag === tag ? null : tag
  search()
}

const filters = reactive<{
  q: string
  difficulty: Difficulty | null
  /** 标签 ID 保持字符串（BigId 序列化为字符串，避免 Number 精度丢失） */
  tag: string | null
  practiceStatus: PracticeStatus | null
  page: number
  pageSize: number
}>({ q: '', difficulty: null, tag: null, practiceStatus: null, page: 1, pageSize: 20 })

/** 已提交筛选：翻页与失败重试沿用这些值，不读取正在编辑的表单状态。 */
let applied: {
  q: string
  difficulty: Difficulty | null
  tag: string | null
  practiceStatus: PracticeStatus | null
} = { q: '', difficulty: null, tag: null, practiceStatus: null }

// 请求序号 + 身份绑定：只有最新一次、且账号未变化的响应可以写回列表状态。
let requestSeq = 0
let listRequest: AbortController | null = null

function currentIdentity(): string | null {
  return auth.user?.id ?? null
}

async function loadTags() {
  try {
    tags.value = (await getTags()).items
  } catch {
    tags.value = []
  }
}

async function loadProblems() {
  const seq = ++requestSeq
  const identity = currentIdentity()
  const generation = auth.sessionGeneration
  listRequest?.abort()
  const request = new AbortController()
  listRequest = request
  const current = () =>
    seq === requestSeq && identity === currentIdentity() && generation === auth.sessionGeneration
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await listProblems(
      {
        q: applied.q || undefined,
        difficulty: applied.difficulty,
        tag: applied.tag,
        practice_status: applied.practiceStatus,
        page: filters.page,
        page_size: filters.pageSize,
        ...(sort.value ? { sort: sort.value } : {}),
      },
      // 401 交本页按请求有效性判断，避免旧请求提前清空当前账号
      { notifyUnauthorized: false, signal: request.signal },
    )
    if (!current()) return
    items.value = data.items
    total.value = data.total
  } catch (error) {
    if (!current()) return
    if (
      error instanceof ApiError &&
      error.status === 401 &&
      (error.code === 'AUTH_REQUIRED' || error.code === 'SESSION_EXPIRED')
    ) {
      if (isAuthenticated.value) {
        // 当前有效请求确认会话失效：与全局 401 处理器一致清空登录态，
        // 身份监听会清除个人筛选并回到公开列表。
        auth.expireSession()
      } else {
        errorMessage.value = error.message
      }
      return
    }
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (current()) {
      listRequest = null
      loading.value = false
    }
  }
}

function persistQuery(replace = false) {
  const query = {
    ...route.query,
    q: applied.q || undefined,
    difficulty: applied.difficulty ?? undefined,
    tag: applied.tag ?? undefined,
    progress: applied.practiceStatus ?? undefined,
    page: filters.page > 1 ? String(filters.page) : undefined,
    size: filters.pageSize !== 20 ? String(filters.pageSize) : undefined,
    sort: sort.value,
  }
  void (replace ? router.replace({ query }) : router.push({ query }))
}

function restoreQuery(query: LocationQuery): boolean {
  const tag = typeof query.tag === 'string' && /^[1-9]\d{0,18}$/.test(query.tag) &&
    BigInt(query.tag) <= 9223372036854775807n ? query.tag : null
  const progress = query.progress
  const pageNumber = typeof query.page === 'string' ? Number(query.page) : 1
  const next: typeof applied = {
    q: typeof query.q === 'string' ? query.q.trim().slice(0, 100) : '',
    difficulty: query.difficulty === 'easy' || query.difficulty === 'medium' ||
      query.difficulty === 'hard' ? query.difficulty : null,
    tag,
    practiceStatus: isAuthenticated.value &&
      (progress === 'solved' || progress === 'attempted' || progress === 'unattempted')
      ? progress : null,
  }
  const page = Number.isSafeInteger(pageNumber) && pageNumber > 0 ? pageNumber : 1
  const requestedSize = Number(query.size)
  const pageSize = [20, 50, 100].includes(requestedSize) ? requestedSize : 20
  const nextSort = typeof query.sort === 'string' && sortKeys.has(query.sort as ProblemSort)
    ? query.sort as ProblemSort : undefined
  if (nextSort === sort.value && JSON.stringify(next) === JSON.stringify(applied) &&
    page === filters.page && pageSize === filters.pageSize) return false
  cancelPick()
  sort.value = nextSort
  applied = next
  Object.assign(filters, next, { page, pageSize })
  return true
}

function search() {
  cancelPick()
  applied = {
    q: filters.q.trim(),
    difficulty: filters.difficulty,
    tag: filters.tag,
    // 匿名请求不得携带本人筛选（后端返回 401），这里兜底清空
    practiceStatus: isAuthenticated.value ? filters.practiceStatus : null,
  }
  filters.page = 1
  persistQuery()
  void loadProblems()
}

function reset() {
  sort.value = undefined
  filters.q = ''
  filters.difficulty = null
  filters.tag = null
  filters.practiceStatus = null
  search()
}

function onPageChange(page: number) {
  if (page === filters.page) return
  filters.page = page
  persistQuery()
  void loadProblems()
}

function onSizeChange(size: number) {
  filters.pageSize = size
  filters.page = 1
  persistQuery()
  void loadProblems()
}

function acceptance(row: ProblemListItem): string {
  if (row.submission_count === 0) return '—'
  return `${Math.round((row.accepted_count / row.submission_count) * 100)}%`
}

// 身份变化（登录/退出/换号/会话失效）：旧账号的列表与个人筛选立即作废，再按新身份重载。
watch([currentIdentity, () => auth.sessionGeneration], () => {
  cancelPick()
  requestSeq += 1 // 丢弃在途响应（成功、失败与 finally 均不得回填）
  applied = { ...applied, practiceStatus: null }
  filters.practiceStatus = null
  filters.page = 1
  persistQuery(true)
  items.value = []
  total.value = 0
  errorMessage.value = ''
  loading.value = false
  void loadProblems()
})

watch(() => route.query, (query) => {
  if (restoreQuery(query)) void loadProblems()
})

onMounted(() => {
  restoreQuery(route.query)
  if (!isAuthenticated.value && route.query.progress) persistQuery(true)
  void loadTags()
  void loadProblems()
})

onBeforeUnmount(() => {
  cancelPick()
  requestSeq += 1 // 离页作废在途响应
  listRequest?.abort()
})
</script>

<template>
  <section class="problems">
    <header class="page-head">
      <h1>题库</h1>
      <router-link class="oj-button" :to="{ name: 'featured-lists' }">精选题单</router-link>
    </header>

    <form class="filters" aria-label="筛选题目" @submit.prevent="search">
      <label class="filter filter-search">
        <span>搜索题目</span>
        <el-input v-model="filters.q" placeholder="输入题名或编号" clearable @clear="search" />
      </label>
      <label class="filter">
        <span>难度</span>
        <el-select v-model="filters.difficulty" aria-label="难度" placeholder="全部难度" clearable>
          <el-option
            v-for="(label, value) in DIFFICULTY_LABELS"
            :key="value"
            :label="label"
            :value="value"
          />
        </el-select>
      </label>
      <label class="filter">
        <span>标签</span>
        <el-select v-model="filters.tag" aria-label="标签" placeholder="全部标签" clearable filterable>
          <el-option v-for="tag in tags" :key="tag.id" :label="tag.name" :value="tag.id" />
        </el-select>
      </label>
      <label v-if="isAuthenticated" class="filter">
        <span>练习状态</span>
        <el-select v-model="filters.practiceStatus" aria-label="练习状态" placeholder="全部状态">
          <el-option label="全部状态" :value="null" />
          <el-option
            v-for="(label, value) in PRACTICE_STATUS_LABELS"
            :key="value"
            :label="label"
            :value="value"
          />
        </el-select>
      </label>
      <div class="filter-actions">
        <el-button type="primary" native-type="submit">搜索</el-button>
        <el-button native-type="button" @click="reset">重置</el-button>
        <el-button native-type="button" :loading="picking" :disabled="applied.practiceStatus === 'solved'"
          @click="pickProblem">随机一题</el-button>
      </div>
    </form>
    <p v-if="pickMessage" role="status" class="pick-message">{{ pickMessage }}</p>
    <div v-if="tags.length" class="quick-tags" role="group" aria-label="快速选择标签">
      <button v-for="tag in tags.slice(0, 12)" :key="tag.id" type="button"
        :aria-pressed="filters.tag === tag.id" @click="toggleTag(tag.id)">{{ tag.name }}</button>
    </div>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      class="state"
      :title="errorMessage"
    >
      <el-button size="small" @click="loadProblems">重试</el-button>
    </el-alert>

    <div v-else class="results" :aria-busy="loading">
      <div class="results-head">
        <h2>练习题目</h2>
        <span>{{ loading ? '正在加载…' : '共 ' + total + ' 题' }}</span>
      </div>
      <table v-if="items.length" class="problem-table" aria-label="练习题目">
        <thead>
          <tr>
            <th scope="col" :aria-sort="sortState('id')">
              <button class="sort-button" type="button" @click="toggleSort('id')">
                题目<span aria-hidden="true">{{ sortState('id') === 'ascending' ? ' ↑' : sortState('id') === 'descending' ? ' ↓' : ' ↕' }}</span>
              </button>
            </th>
            <th scope="col" :aria-sort="sortState('difficulty')">
              <button class="sort-button" type="button" @click="toggleSort('difficulty')">
                难度<span aria-hidden="true">{{ sortState('difficulty') === 'ascending' ? ' ↑' : sortState('difficulty') === 'descending' ? ' ↓' : ' ↕' }}</span>
              </button>
            </th>
            <th v-if="isAuthenticated" scope="col">练习状态</th>
            <th scope="col" :aria-sort="sortState('acceptance')">
              <button class="sort-button" type="button" @click="toggleSort('acceptance')">
                通过率<span aria-hidden="true">{{ sortState('acceptance') === 'ascending' ? ' ↑' : sortState('acceptance') === 'descending' ? ' ↓' : ' ↕' }}</span>
              </button>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in items" :key="row.id">
            <td>
              <router-link :to="{ name: 'problem-detail', params: { slug: row.slug } }" class="problem-link">
                <span class="problem-number">#{{ row.id }}</span>
                <span>{{ row.title }}</span>
              </router-link>
              <div v-if="row.tags.length" class="tags">
                <span v-for="tag in row.tags" :key="tag.id">{{ tag.name }}</span>
              </div>
            </td>
            <td>
              <span class="difficulty" :class="row.difficulty">{{ DIFFICULTY_LABELS[row.difficulty] }}</span>
            </td>
            <td v-if="isAuthenticated" class="practice-cell">
              <span
                v-if="row.my_practice_status"
                class="practice-status"
                :class="PRACTICE_STATUS_TYPES[row.my_practice_status]"
              >
                {{ PRACTICE_STATUS_LABELS[row.my_practice_status] }}
              </span>
              <span v-else>—</span>
            </td>
            <td class="acceptance">{{ acceptance(row) }}</td>
          </tr>
        </tbody>
      </table>
      <LoadingSkeleton v-else-if="loading" label="正在加载题目" :rows="5" />
      <p v-else class="empty">没有符合条件的题目。试试修改或重置筛选。</p>
      <div v-if="total" class="pager">
        <el-pagination
          :current-page="filters.page"
          :page-size="filters.pageSize"
          :page-sizes="[10, 20, 50]"
          :total="total"
          :pager-count="5"
          layout="sizes, prev, pager, next"
          @current-change="onPageChange"
          @size-change="onSizeChange"
        />
      </div>
    </div>
  </section>
</template>

<style scoped>
.page-head { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 14px;
  margin-bottom: 24px;
}

.filter {
  display: grid;
  gap: 5px;
  min-width: 0;
  width: min(100%, 156px);
  color: var(--muted);
  font-size: 0.8125rem;
  font-weight: 600;
}

.filter-search {
  width: auto;
  flex: 1 1 240px;
}

.filter :deep(.el-select),
.filter :deep(.el-input) {
  width: 100%;
}

.filter-actions {
  display: flex;
  gap: 8px;
}

.filter-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.results {
  min-width: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}

.results-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 18px;
  align-items: baseline;
}

.results-head h2 {
  margin: 0;
  font-size: 1rem;
}

.results-head span {
  color: var(--muted);
  font-size: 0.8125rem;
}

.problem-table {
  width: 100%;
  table-layout: auto;
  border-collapse: collapse;
  text-align: left;
  vertical-align: middle;
}

.problem-table th,
.problem-table td {
  padding: 13px 16px;
  border-bottom: 1px solid var(--line);
}

.problem-table th {
  background: var(--subtle);
  color: var(--muted);
  font-size: 0.8125rem;
  font-weight: 650;
  white-space: nowrap;
}

.problem-table th:first-child {
  width: 100%;
}

.problem-table tbody tr:hover {
  background: var(--subtle);
}

.problem-link {
  display: flex;
  align-items: baseline;
  gap: 10px;
  color: var(--ink);
  text-decoration: none;
  font-weight: 650;
  overflow-wrap: anywhere;
}

.problem-link:hover {
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.problem-number,
.acceptance {
  color: var(--muted);
  font: 400 0.8125rem/1.4 var(--mono);
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 8px;
  margin-top: 5px;
  color: var(--muted);
  font-size: 0.75rem;
  overflow-wrap: anywhere;
}

.difficulty,
.practice-status {
  display: inline-block;
  border-radius: 5px;
  padding: 3px 7px;
  color: var(--muted);
  background: var(--subtle);
  font-size: 0.75rem;
  white-space: nowrap;
}

.difficulty.easy,
.practice-status.success {
  color: var(--accent-strong);
  background: var(--accent-soft);
}

.difficulty.medium,
.practice-status.warning {
  color: var(--amber);
  background: color-mix(in srgb, var(--amber) 12%, var(--surface));
}

.difficulty.hard {
  color: var(--danger);
  background: color-mix(in srgb, var(--danger) 12%, var(--surface));
}

.pager {
  display: flex;
  justify-content: flex-end;
  padding: 14px 16px;
}

.pager :deep(.el-pagination) {
  flex-wrap: wrap;
  row-gap: 6px;
}

.empty {
  margin: 0;
  padding: 24px 18px;
  border-top: 1px solid var(--line);
  color: var(--muted);
}

@media (max-width: 590px) {
  .filters {
    gap: 10px;
  }

  .filter-search {
    flex-basis: 100%;
  }

  .filter:not(.filter-search) {
    width: auto;
    flex: 1 0 94px;
  }

  .filters :deep(.el-input__wrapper),
  .filters :deep(.el-select__wrapper),
  .filter-actions :deep(.el-button) {
    min-height: 40px;
  }

  .problem-table th,
  .problem-table td {
    padding-inline: 8px;
  }

  .problem-table td:first-child {
    padding-inline-start: 12px;
  }

  .problem-link {
    display: grid;
    gap: 3px;
  }

  .difficulty,
  .practice-status {
    padding-inline: 4px;
    white-space: normal;
    overflow-wrap: anywhere;
  }
}
.sort-button, .quick-tags button {
  border: 0; background: transparent; color: inherit; font: inherit; cursor: pointer;
}
.sort-button { padding: 0; white-space: nowrap; }
.quick-tags { display: flex; gap: 8px; overflow-x: auto; padding: 5px 3px 12px; }
.quick-tags button {
  white-space: nowrap; border: 1px solid var(--line); border-radius: 99px; padding: 4px 10px;
}
.quick-tags button[aria-pressed='true'] { background: var(--accent-soft); color: var(--accent-strong); }
.pick-message { color: var(--muted); }
</style>
