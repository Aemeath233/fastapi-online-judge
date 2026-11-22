<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

import {
  DIFFICULTY_LABELS,
  getTags,
  listProblems,
  type Difficulty,
  type PracticeStatus,
  type ProblemListItem,
  type Tag,
} from '@/api/problems'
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
const isAuthenticated = computed(() => auth.isAuthenticated)

const loading = ref(false)
const errorMessage = ref('')
const items = ref<ProblemListItem[]>([])
const tags = ref<Tag[]>([])
const total = ref(0)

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
      },
      // 401 交本页按请求有效性判断，避免旧请求提前清空当前账号
      { notifyUnauthorized: false },
    )
    if (seq !== requestSeq || identity !== currentIdentity()) return
    items.value = data.items
    total.value = data.total
  } catch (error) {
    if (seq !== requestSeq || identity !== currentIdentity()) return
    if (
      error instanceof ApiError &&
      error.status === 401 &&
      (error.code === 'AUTH_REQUIRED' || error.code === 'SESSION_EXPIRED')
    ) {
      if (isAuthenticated.value) {
        // 当前有效请求确认会话失效：与全局 401 处理器一致清空登录态，
        // 身份监听会清除个人筛选并回到公开列表。
        auth.user = null
        auth.csrfToken = null
        auth.sessionStatus = 'anonymous'
      } else {
        errorMessage.value = error.message
      }
      return
    }
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (seq === requestSeq && identity === currentIdentity()) loading.value = false
  }
}

function search() {
  applied = {
    q: filters.q.trim(),
    difficulty: filters.difficulty,
    tag: filters.tag,
    // 匿名请求不得携带本人筛选（后端返回 401），这里兜底清空
    practiceStatus: isAuthenticated.value ? filters.practiceStatus : null,
  }
  filters.page = 1
  void loadProblems()
}

function reset() {
  filters.q = ''
  filters.difficulty = null
  filters.tag = null
  filters.practiceStatus = null
  search()
}

function onPageChange(page: number) {
  filters.page = page
  void loadProblems()
}

function onSizeChange(size: number) {
  filters.pageSize = size
  filters.page = 1
  void loadProblems()
}

function acceptance(row: ProblemListItem): string {
  if (row.submission_count === 0) return '—'
  return `${Math.round((row.accepted_count / row.submission_count) * 100)}%`
}

// 身份变化（登录/退出/换号/会话失效）：旧账号的列表与个人筛选立即作废，再按新身份重载。
watch(currentIdentity, (next, previous) => {
  if (next === previous) return
  requestSeq += 1 // 丢弃在途响应（成功、失败与 finally 均不得回填）
  applied = { ...applied, practiceStatus: null }
  filters.practiceStatus = null
  filters.page = 1
  items.value = []
  total.value = 0
  errorMessage.value = ''
  loading.value = false
  void loadProblems()
})

onMounted(() => {
  void loadTags()
  void loadProblems()
})

onBeforeUnmount(() => {
  requestSeq += 1 // 离页作废在途响应
})
</script>

<template>
  <section class="problems">
    <header class="head">
      <h2>题库</h2>
      <div class="filters">
        <el-input
          v-model="filters.q"
          placeholder="搜索题目标题/编号"
          clearable
          class="search"
          @keyup.enter="search"
          @clear="search"
        />
        <el-select v-model="filters.difficulty" placeholder="难度" clearable class="select">
          <el-option
            v-for="(label, value) in DIFFICULTY_LABELS"
            :key="value"
            :label="label"
            :value="value"
          />
        </el-select>
        <el-select v-model="filters.tag" placeholder="标签" clearable filterable class="select">
          <el-option v-for="tag in tags" :key="tag.id" :label="tag.name" :value="tag.id" />
        </el-select>
        <el-select
          v-if="isAuthenticated"
          v-model="filters.practiceStatus"
          placeholder="全部"
          class="select"
        >
          <el-option label="全部" :value="null" />
          <el-option
            v-for="(label, value) in PRACTICE_STATUS_LABELS"
            :key="value"
            :label="label"
            :value="value"
          />
        </el-select>
        <el-button type="primary" @click="search">搜索</el-button>
        <el-button @click="reset">重置</el-button>
      </div>
    </header>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      class="state"
      :title="errorMessage"
    >
      <el-button size="small" @click="loadProblems">重试</el-button>
    </el-alert>

    <el-table
      v-else
      v-loading="loading"
      :data="items"
      row-key="id"
      class="table"
      empty-text="暂无题目"
      @row-click="(row: ProblemListItem) => $router.push(`/problems/${row.slug}`)"
    >
      <el-table-column prop="id" label="#" width="80" />
      <el-table-column prop="slug" label="编号" width="180" />
      <el-table-column prop="title" label="标题" min-width="220" />
      <el-table-column label="难度" width="100">
        <template #default="{ row }">
          <el-tag size="small" :type="row.difficulty === 'easy' ? 'success' : row.difficulty === 'hard' ? 'danger' : 'warning'">
            {{ DIFFICULTY_LABELS[row.difficulty as Difficulty] }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="标签" min-width="160">
        <template #default="{ row }">
          <el-tag v-for="tag in row.tags" :key="tag.id" size="small" type="info" class="tag">
            {{ tag.name }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column v-if="isAuthenticated" label="练习状态" width="100">
        <template #default="{ row }">
          <el-tag
            v-if="row.my_practice_status"
            size="small"
            :type="PRACTICE_STATUS_TYPES[row.my_practice_status as PracticeStatus]"
          >
            {{ PRACTICE_STATUS_LABELS[row.my_practice_status as PracticeStatus] }}
          </el-tag>
          <span v-else>—</span>
        </template>
      </el-table-column>
      <el-table-column label="通过率" width="100">
        <template #default="{ row }">{{ acceptance(row) }}</template>
      </el-table-column>
    </el-table>

    <div v-if="!errorMessage" class="pager">
      <el-pagination
        :current-page="filters.page"
        :page-size="filters.pageSize"
        :page-sizes="[10, 20, 50]"
        :total="total"
        layout="total, sizes, prev, pager, next"
        @current-change="onPageChange"
        @size-change="onSizeChange"
      />
    </div>
  </section>
</template>

<style scoped>
.problems {
  padding-top: 8px;
}

.head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.search {
  width: 220px;
}

.select {
  width: 130px;
}

.table {
  cursor: pointer;
}

.tag {
  margin-right: 4px;
}

.state {
  margin-bottom: 12px;
}

.pager {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
</style>
