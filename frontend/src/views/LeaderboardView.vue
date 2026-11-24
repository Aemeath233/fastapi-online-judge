<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { ApiError } from '@/api/http'
import { getPracticeRankings, type PracticeRankingEntry } from '@/api/rankings'

const loading = ref(false)
const errorMessage = ref('')
const items = ref<PracticeRankingEntry[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const includeZero = ref(true)
const generatedAt = ref('')
const cacheHit = ref(false)
const ruleVersion = ref('')

function formatTime(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

async function load(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await getPracticeRankings({
      page: page.value,
      page_size: pageSize.value,
      include_zero: includeZero.value,
    })
    items.value = data.items
    total.value = data.total
    generatedAt.value = data.generated_at
    cacheHit.value = data.cache_hit
    ruleVersion.value = data.rule_version
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    loading.value = false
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
    <header class="head page-head">
      <div>
        <h1 class="page-title">练习排行榜</h1>
        <p class="meta">
          规则 {{ ruleVersion || 'practice-v1' }} · 生成于 {{ formatTime(generatedAt) }}
          <el-tag v-if="cacheHit" size="small" type="info" effect="plain">缓存</el-tag>
        </p>
      </div>
      <div class="actions">
        <el-switch
          v-model="includeZero"
          active-text="显示零通过"
          @change="search"
        />
        <el-button :loading="loading" @click="load">刷新</el-button>
      </div>
    </header>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    />

    <el-table v-loading="loading" :data="items" class="table oj-table" empty-text="暂无排行数据">
      <el-table-column prop="rank" label="排名" width="80" />
      <el-table-column label="用户">
        <template #default="{ row }">
          <router-link :to="`/users/${row.user.username}`">{{ row.user.nickname }}</router-link>
          <span class="username">@{{ row.user.username }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="solved" label="通过题数" width="110" />
      <el-table-column label="最近 AC" width="200">
        <template #default="{ row }">{{ formatTime(row.last_ac_at) }}</template>
      </el-table-column>
      <el-table-column prop="practice_submissions" label="练习提交" width="110" />
      <el-table-column prop="practice_accepted" label="有效 AC" width="110" />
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
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}

.head h2 {
  margin: 0 0 6px;
}

.meta {
  margin: 0;
  color: #4e5969;
  font-size: 13px;
}

.actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.state {
  margin: 12px 0;
}

.table {
  margin-top: 16px;
  background: #fff;
}

.table :deep(a) {
  color: #165dff;
  text-decoration: none;
}

.username {
  margin-left: 8px;
  color: #86909c;
  font-size: 12px;
}

.pager {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
</style>
