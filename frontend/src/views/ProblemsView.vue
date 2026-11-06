<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  DIFFICULTY_LABELS,
  getTags,
  listProblems,
  type Difficulty,
  type ProblemListItem,
  type Tag,
} from '@/api/problems'
import { ApiError } from '@/api/http'

const loading = ref(false)
const errorMessage = ref('')
const items = ref<ProblemListItem[]>([])
const tags = ref<Tag[]>([])
const total = ref(0)

const filters = reactive<{
  q: string
  difficulty: Difficulty | null
  tag: number | null
  page: number
  pageSize: number
}>({ q: '', difficulty: null, tag: null, page: 1, pageSize: 20 })

async function loadTags() {
  try {
    tags.value = (await getTags()).items
  } catch {
    tags.value = []
  }
}

async function loadProblems() {
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await listProblems({
      q: filters.q.trim() || undefined,
      difficulty: filters.difficulty,
      tag: filters.tag,
      page: filters.page,
      page_size: filters.pageSize,
    })
    items.value = data.items
    total.value = data.total
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    loading.value = false
  }
}

function search() {
  filters.page = 1
  void loadProblems()
}

function reset() {
  filters.q = ''
  filters.difficulty = null
  filters.tag = null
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

onMounted(() => {
  void loadTags()
  void loadProblems()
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
          <el-option v-for="tag in tags" :key="tag.id" :label="tag.name" :value="Number(tag.id)" />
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
