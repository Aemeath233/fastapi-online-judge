<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter, type LocationQuery } from 'vue-router'

import { ApiError } from '@/api/http'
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
import OjIcon, { type OjIconName } from '@/components/OjIcon.vue'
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

const PRACTICE_STATUS_ICONS: Record<PracticeStatus, OjIconName> = {
  solved: 'check-circle',
  attempted: 'clock',
  unattempted: 'circle',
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

function acceptanceRate(row: ProblemListItem): number {
  if (row.submission_count === 0) return 0
  return Math.round((row.accepted_count / row.submission_count) * 100)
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
    <header class="page-head oj-stagger" style="--stagger: 0">
      <div class="head-title-wrap">
        <h1>题库</h1>
        <span v-if="!loading || total > 0" class="total-pill">{{ total }} 题</span>
      </div>
      <router-link class="oj-button featured-btn" :to="{ name: 'featured-lists' }">
        <OjIcon name="bookmark" :size="15" />
        <span>精选题单</span>
      </router-link>
    </header>

    <div class="filter-panel oj-stagger" style="--stagger: 1">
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
          <el-button type="primary" native-type="submit"><OjIcon name="search" :size="14" />搜索</el-button>
          <el-button native-type="button" @click="reset"><OjIcon name="rotate" :size="14" />重置</el-button>
          <el-button
            native-type="button"
            class="pick-btn"
            :loading="picking"
            :disabled="applied.practiceStatus === 'solved'"
            @click="pickProblem"
          ><OjIcon name="shuffle" :size="14" />随机一题</el-button>
        </div>
      </form>

      <p v-if="pickMessage" role="status" class="pick-message">{{ pickMessage }}</p>

      <div v-if="tags.length" class="quick-tags" role="group" aria-label="快速选择标签">
        <button
          v-for="tag in tags.slice(0, 12)"
          :key="tag.id"
          type="button"
          :aria-pressed="filters.tag === tag.id"
          @click="toggleTag(tag.id)"
        >
          {{ tag.name }}
        </button>
      </div>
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

    <div v-else class="results oj-stagger" style="--stagger: 2" :aria-busy="loading">
      <div class="results-head">
        <h2>练习题目</h2>
        <span class="results-count">{{ loading ? '正在加载…' : '共 ' + total + ' 题' }}</span>
      </div>
      <table v-if="items.length" class="problem-table" aria-label="练习题目">
        <thead>
          <tr>
            <th scope="col" :aria-sort="sortState('id')">
              <button class="sort-button" :class="{ active: sortState('id') !== 'none' }" type="button" @click="toggleSort('id')">
                题目<span class="sort-arrow" aria-hidden="true">{{ sortState('id') === 'ascending' ? ' ↑' : sortState('id') === 'descending' ? ' ↓' : ' ↕' }}</span>
              </button>
            </th>
            <th scope="col" :aria-sort="sortState('difficulty')">
              <button class="sort-button" :class="{ active: sortState('difficulty') !== 'none' }" type="button" @click="toggleSort('difficulty')">
                难度<span class="sort-arrow" aria-hidden="true">{{ sortState('difficulty') === 'ascending' ? ' ↑' : sortState('difficulty') === 'descending' ? ' ↓' : ' ↕' }}</span>
              </button>
            </th>
            <th v-if="isAuthenticated" scope="col">练习状态</th>
            <th scope="col" :aria-sort="sortState('acceptance')">
              <button class="sort-button" :class="{ active: sortState('acceptance') !== 'none' }" type="button" @click="toggleSort('acceptance')">
                通过率<span class="sort-arrow" aria-hidden="true">{{ sortState('acceptance') === 'ascending' ? ' ↑' : sortState('acceptance') === 'descending' ? ' ↓' : ' ↕' }}</span>
              </button>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(row, index) in items"
            :key="row.id"
            class="oj-stagger"
            :style="{ '--stagger': Math.min(index, 12) }"
          >
            <td>
              <router-link :to="{ name: 'problem-detail', params: { slug: row.slug } }" class="problem-link">
                <span class="problem-number">#{{ row.id }}</span>
                <span class="problem-title-text">{{ row.title }}</span>
              </router-link>
              <div v-if="row.tags.length" class="tags">
                <span v-for="tag in row.tags" :key="tag.id" class="tag-chip">{{ tag.name }}</span>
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
                <OjIcon :name="PRACTICE_STATUS_ICONS[row.my_practice_status]" :size="13" />
                <span>{{ PRACTICE_STATUS_LABELS[row.my_practice_status] }}</span>
              </span>
              <span v-else>—</span>
            </td>
            <td class="acceptance">
              <div class="acceptance-cell">
                <span>{{ acceptance(row) }}</span>
                <span v-if="row.submission_count > 0" class="acceptance-track" aria-hidden="true">
                  <span class="acceptance-fill" :style="{ width: `${acceptanceRate(row)}%` }" />
                </span>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
      <LoadingSkeleton v-else-if="loading" variant="table" label="正在加载题目" :rows="6" />
      <div v-else class="empty">
        <OjIcon name="search" :size="20" />
        <p>没有符合条件的题目。试试修改或重置筛选。</p>
      </div>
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
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 20px;
}

.head-title-wrap {
  display: flex;
  align-items: center;
  gap: 12px;
}

.total-pill {
  padding: 4px 11px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-strong);
  font: 700 0.8125rem/1.3 var(--mono);
}

.filter-panel {
  padding: 16px 18px;
  margin-bottom: 20px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
}

.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 12px 14px;
}

.filter {
  display: grid;
  gap: 6px;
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
  flex-wrap: wrap;
  gap: 8px;
}

.filter-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.filter-actions :deep(.el-button > span) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.quick-tags {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  padding: 12px 2px 2px;
  margin-top: 12px;
  border-top: 1px solid var(--line);
}

.quick-tags button {
  border: 1px solid var(--line);
  border-radius: 999px;
  padding: 5px 12px;
  background: var(--subtle);
  color: var(--muted);
  font: inherit;
  font-size: 0.8125rem;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
  transition:
    transform var(--dur-fast) var(--ease-spring),
    background-color var(--dur-fast) ease,
    border-color var(--dur-fast) ease,
    color var(--dur-fast) ease,
    box-shadow var(--dur-fast) ease;
}

.quick-tags button:hover {
  border-color: var(--accent);
  color: var(--accent-strong);
  transform: translateY(-1px);
}

.quick-tags button[aria-pressed='true'] {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--on-accent);
  box-shadow: 0 3px 10px var(--accent-glow);
}

.pick-message {
  margin: 10px 0 0;
  color: var(--muted);
  font-size: 0.85rem;
}

.results {
  min-width: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
}

.results-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 15px 18px;
  align-items: baseline;
  border-bottom: 1px solid var(--line);
}

.results-head h2 {
  margin: 0;
  font-size: 1rem;
  font-weight: 750;
}

.results-count {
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

.problem-table tbody tr {
  transition: background-color var(--dur-fast) ease;
}

.problem-table tbody tr td:first-child {
  box-shadow: inset 3px 0 0 transparent;
  transition: box-shadow var(--dur-fast) ease;
}

.problem-table tbody tr:hover {
  background: var(--accent-soft);
}

.problem-table tbody tr:hover td:first-child {
  box-shadow: inset 3px 0 0 var(--accent);
}

.sort-button {
  border: 0;
  padding: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  white-space: nowrap;
  cursor: pointer;
  transition: color var(--dur-fast) ease;
}

.sort-button:hover,
.sort-button.active {
  color: var(--accent-strong);
}

.problem-link {
  display: flex;
  align-items: baseline;
  gap: 10px;
  color: var(--ink);
  text-decoration: none;
  font-weight: 650;
  overflow-wrap: anywhere;
  transition: color var(--dur-fast) ease;
}

.problem-link:hover {
  color: var(--accent-strong);
}

.problem-link:hover .problem-title-text {
  text-decoration: underline;
  text-underline-offset: 3px;
}

.problem-number,
.acceptance {
  color: var(--muted);
  font: 500 0.8125rem/1.4 var(--mono);
  font-variant-numeric: tabular-nums;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 6px;
}

.tag-chip {
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--subtle);
  border: 1px solid var(--line);
  color: var(--muted);
  font-size: 0.72rem;
  font-weight: 550;
}

.difficulty,
.practice-status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border-radius: 999px;
  padding: 3px 10px;
  color: var(--muted);
  background: var(--subtle);
  border: 1px solid var(--line);
  font-size: 0.75rem;
  font-weight: 650;
  white-space: nowrap;
}

.difficulty.easy,
.practice-status.success {
  color: var(--easy);
  background: var(--easy-bg);
  border-color: var(--easy-border);
}

.difficulty.medium,
.practice-status.warning {
  color: var(--medium);
  background: var(--medium-bg);
  border-color: var(--medium-border);
}

.difficulty.hard {
  color: var(--hard);
  background: var(--hard-bg);
  border-color: var(--hard-border);
}

.practice-status.info {
  color: var(--muted);
  background: var(--subtle);
}

.acceptance-cell {
  display: grid;
  gap: 4px;
  justify-items: start;
}

.acceptance-track {
  display: block;
  width: 48px;
  height: 4px;
  border-radius: 999px;
  background: var(--subtle-hover);
  overflow: hidden;
}

.acceptance-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--accent), var(--accent-strong));
  transition: width var(--dur-slow) var(--ease-out);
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
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 36px 18px;
  color: var(--muted);
}

.empty p {
  margin: 0;
}

@media (max-width: 590px) {
  .filter-panel {
    padding: 14px;
  }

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
    padding-inline: 7px;
    white-space: normal;
    overflow-wrap: anywhere;
  }

  .acceptance-track {
    display: none;
  }
}
</style>
