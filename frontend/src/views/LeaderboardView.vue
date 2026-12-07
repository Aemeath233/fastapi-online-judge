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
    <header class="page-head oj-stagger" style="--stagger: 0">
      <div>
        <h1 class="page-title">练习排行榜</h1>
        <p>按公开练习题累计通过数与最近通过时间排序。</p>
      </div>
    </header>

    <div class="surface-shell oj-stagger" style="--stagger: 1">
      <div class="toolbar">
        <el-switch
          v-model="includeZero"
          active-text="显示尚未通过题目的用户"
          @change="search"
        />
        <el-button :loading="loading" @click="load"><OjIcon name="rotate" :size="14" />刷新</el-button>
      </div>

      <div v-if="errorMessage" class="error-wrap">
        <el-alert
          type="error"
          :closable="false"
          :title="errorMessage"
        />
      </div>

      <el-table
        v-else-if="loading || items.length > 0"
        v-loading="loading"
        :data="items"
        class="oj-table table-inner"
      >
        <el-table-column label="排名" width="88">
          <template #default="{ row }">
            <span class="oj-rank-badge" :data-rank="row.rank">{{ row.rank }}</span>
          </template>
        </el-table-column>
        <el-table-column label="用户" min-width="200">
          <template #default="{ row }">
            <div class="competitor">
              <span class="avatar" aria-hidden="true">{{ initialOf(row.user.nickname || row.user.username) }}</span>
              <router-link :to="`/users/${row.user.username}`">{{ row.user.nickname }}</router-link>
              <span class="username">@{{ row.user.username }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="通过题数" width="116" align="right">
          <template #default="{ row }">
            <span class="solved-count">{{ row.solved }}</span>
          </template>
        </el-table-column>
        <el-table-column label="最近通过" width="200">
          <template #default="{ row }">
            <span class="time-cell">{{ formatTime(row.last_ac_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="练习提交" width="110" align="right">
          <template #default="{ row }">
            <span class="mono-num">{{ row.practice_submissions }}</span>
          </template>
        </el-table-column>
        <el-table-column label="通过次数" width="110" align="right">
          <template #default="{ row }">
            <span class="mono-num">{{ row.practice_accepted }}</span>
          </template>
        </el-table-column>
      </el-table>

      <div v-else class="oj-empty">
        <span class="oj-empty-icon" aria-hidden="true">
          <OjIcon name="chart" :size="18" />
        </span>
        <p class="oj-empty-title">暂无排行记录</p>
        <p class="oj-empty-desc">完成公开练习题并通过评测后，你的成绩会出现在排行榜上。</p>
        <div class="oj-empty-actions">
          <router-link to="/problems" class="oj-button oj-button--primary">前往题库</router-link>
        </div>
      </div>

      <div v-if="!errorMessage && total > 0" class="pager">
        <el-pagination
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
    </div>
  </section>
</template>

<style scoped>
.surface-shell {
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--line);
}

.toolbar :deep(.el-switch__label) {
  color: var(--muted);
  font-weight: 500;
}

.toolbar :deep(.el-switch__label.is-active) {
  color: var(--ink);
  font-weight: 550;
}

.toolbar :deep(.el-button > span) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.error-wrap {
  padding: 16px;
}

.table-inner.el-table {
  border: 0;
  border-radius: 0;
  box-shadow: none;
}

.competitor {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 9px;
}

.avatar {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-size: 0.78rem;
  font-weight: 700;
  flex-shrink: 0;
}

.username {
  color: var(--muted);
  font-size: 0.8125rem;
}

.solved-count {
  font: 700 0.95rem/1 var(--mono);
  font-variant-numeric: tabular-nums;
  color: var(--accent-strong);
}

.mono-num {
  font-family: var(--mono);
  font-variant-numeric: tabular-nums;
  color: var(--ink-secondary);
}

.time-cell {
  color: var(--muted);
  font-size: 0.85rem;
  font-variant-numeric: tabular-nums;
}

.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 16px;
  border-top: 1px solid var(--line);
}
</style>
