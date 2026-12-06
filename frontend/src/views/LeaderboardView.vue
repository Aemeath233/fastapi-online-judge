<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { ApiError } from '@/api/http'
import { getPracticeRankings, type PracticeRankingEntry } from '@/api/rankings'
import OjIcon from '@/components/OjIcon.vue'
import { useLatestRead } from '@/composables/latestRead'

const loading = ref(false)
const errorMessage = ref('')
const items = ref<PracticeRankingEntry[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const includeZero = ref(true)

function formatTime(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function initialOf(name: string): string {
  return name.trim().slice(0, 1).toUpperCase() || 'U'
}

const listRequest = useLatestRead()

async function load(): Promise<void> {
  const { current, options } = listRequest.begin()
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await getPracticeRankings({
      page: page.value,
      page_size: pageSize.value,
      include_zero: includeZero.value,
    }, options)
    if (!current()) return
    items.value = data.items
    total.value = data.total
  } catch (error) {
    if (!current()) return
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (current()) loading.value = false
  }
}

function search(): void {
  page.value = 1
  void load()
}

function onPageChange(value: number): void {
  page.value = value
  void load()
}

onMounted(() => void load())
</script>

<template>
  <section class="rankings">
    <header class="head page-head oj-stagger" style="--stagger: 0">
      <div class="head-title">
        <span class="head-icon" aria-hidden="true">
          <OjIcon name="trophy" :size="20" />
        </span>
        <div>
          <h1 class="page-title">练习排行榜</h1>
          <p>按公开练习题累计通过数与最近通过时间排序。</p>
        </div>
      </div>
      <div class="actions">
        <el-switch
          v-model="includeZero"
          active-text="显示尚未通过题目的用户"
          @change="search"
        />
        <el-button :loading="loading" @click="load"><OjIcon name="rotate" :size="14" />刷新</el-button>
      </div>
    </header>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    />

    <el-table v-loading="loading" :data="items" class="oj-table oj-stagger" style="--stagger: 1" empty-text="暂无排名">
      <el-table-column label="排名" width="84">
        <template #default="{ row }">
          <span class="oj-rank-badge" :data-rank="row.rank">{{ row.rank }}</span>
        </template>
      </el-table-column>
      <el-table-column label="用户" min-width="190">
        <template #default="{ row }">
          <div class="competitor">
            <span class="avatar" aria-hidden="true">{{ initialOf(row.user.nickname || row.user.username) }}</span>
            <router-link :to="`/users/${row.user.username}`">{{ row.user.nickname }}</router-link>
            <span class="username">@{{ row.user.username }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="通过题数" width="110">
        <template #default="{ row }">
          <span class="solved-count">{{ row.solved }}</span>
        </template>
      </el-table-column>
      <el-table-column label="最近通过" width="200">
        <template #default="{ row }">
          <span class="time-cell">{{ formatTime(row.last_ac_at) }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="practice_submissions" label="练习提交" width="110" />
      <el-table-column prop="practice_accepted" label="通过次数" width="110" />
    </el-table>

    <div class="pager">
      <el-pagination
        background
        layout="total, sizes, prev, pager, next"
        :total="total"
        :current-page="page"
        :page-size="pageSize"
        :page-sizes="[10, 20, 50]"
        @current-change="onPageChange"
        @size-change="
          (size: number) => {
            pageSize = size
            page = 1
            void load()
          }
        "
      />
    </div>
  </section>
</template>

<style scoped>
.head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 20px;
}

.head-title {
  display: flex;
  align-items: center;
  gap: 14px;
}

.head-icon {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: var(--accent-soft);
  border: 1px solid var(--easy-border);
  color: var(--accent-strong);
  flex-shrink: 0;
}

.actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  padding: 10px 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-xs);
}

.actions :deep(.el-button > span) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.state {
  margin: 14px 0;
}

.competitor {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
}

.avatar {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-size: 0.75rem;
  font-weight: 800;
  flex-shrink: 0;
}

.username {
  color: var(--muted);
  font-size: 12px;
}

.solved-count {
  font: 700 0.95rem/1 var(--mono);
  color: var(--accent-strong);
}

.time-cell {
  color: var(--muted);
  font-size: 0.85rem;
  font-variant-numeric: tabular-nums;
}

.pager {
  margin-top: 18px;
  display: flex;
  justify-content: flex-end;
}
</style>
