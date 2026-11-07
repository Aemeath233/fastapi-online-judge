<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import {
  STANDING_STATUS_LABELS,
  contestSettlementLabel,
  formatPenaltySeconds,
  getContestStandings,
  standingStatusType,
  type ContestStandingProblem,
  type ContestStandingsResponse,
} from '@/api/contests'
import { ApiError } from '@/api/http'

const route = useRoute()

const loading = ref(false)
const errorMessage = ref('')
const data = ref<ContestStandingsResponse | null>(null)
const page = ref(1)
const pageSize = ref(20)
let loadGeneration = 0
let disposed = false

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

async function load(id: string): Promise<void> {
  const generation = ++loadGeneration
  loading.value = true
  errorMessage.value = ''
  try {
    const result = await getContestStandings(id, page.value, pageSize.value)
    if (disposed || generation !== loadGeneration || String(route.params.id) !== id) return
    data.value = result
  } catch (error) {
    if (disposed || generation !== loadGeneration) return
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (!disposed && generation === loadGeneration) loading.value = false
  }
}

function onPageChange(value: number): void {
  page.value = value
  void load(String(route.params.id))
}

watch(
  () => route.params.id,
  (id) => {
    if (typeof id !== 'string' || !id) return
    page.value = 1
    void load(id)
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  disposed = true
  loadGeneration += 1
})
</script>

<template>
  <section v-loading="loading" class="standings">
    <header class="head">
      <div>
        <h2>比赛榜单</h2>
        <p v-if="data" class="meta">
          规则 {{ data.rule_version }} · 生成于 {{ formatTime(data.generated_at) }}
        </p>
      </div>
      <div v-if="data" class="badges">
        <el-tag :type="data.provisional ? 'warning' : 'success'">
          {{ contestSettlementLabel(data.provisional) }}
        </el-tag>
        <el-tag type="info" effect="plain">待判 {{ data.pending_count }}</el-tag>
        <el-tag v-if="data.unresolved_system_errors > 0" type="danger" effect="plain">
          未确认系统错误 {{ data.unresolved_system_errors }}
        </el-tag>
        <el-button size="small" @click="load(String(route.params.id))">刷新</el-button>
      </div>
    </header>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    >
      <div class="alert-actions">
        <el-button size="small" @click="load(String(route.params.id))">重试</el-button>
        <el-button size="small" @click="$router.push(`/contests/${route.params.id}`)">
          返回比赛
        </el-button>
      </div>
    </el-alert>

    <template v-else-if="data">
      <el-alert
        v-if="data.provisional"
        type="warning"
        :closable="false"
        class="state"
        title="榜单为临时结果，待判提交或未确认系统错误可能改变名次。"
      />

      <el-table :data="data.items" empty-text="暂无榜单数据" class="table">
        <el-table-column type="expand">
          <template #default="{ row }">
            <div class="problem-grid">
              <div v-for="item in row.problems as ContestStandingProblem[]" :key="item.label" class="problem-cell">
                <span class="problem-label">{{ item.label }}</span>
                <el-tag :type="standingStatusType(item.status)" size="small">
                  {{ STANDING_STATUS_LABELS[item.status] }}
                </el-tag>
                <span class="attempts">{{ item.attempts }} 次</span>
                <span v-if="item.penalty_seconds > 0" class="penalty">
                  罚时 {{ formatPenaltySeconds(item.penalty_seconds) }}
                </span>
                <span v-if="item.first_ac_at" class="first-ac">
                  AC {{ formatTime(item.first_ac_at) }}
                </span>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="rank" label="排名" width="80" />
        <el-table-column label="用户" min-width="180">
          <template #default="{ row }">
            <router-link :to="`/users/${row.user.username}`">{{ row.user.nickname }}</router-link>
            <span class="username">@{{ row.user.username }}</span>
            <el-tag v-if="row.status === 'disabled'" size="small" type="info">禁用</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="solved" label="通过" width="80" />
        <el-table-column label="罚时" width="140">
          <template #default="{ row }">{{ formatPenaltySeconds(row.penalty_seconds) }}</template>
        </el-table-column>
        <el-table-column label="最后 AC" width="180">
          <template #default="{ row }">{{ formatTime(row.last_ac_at) }}</template>
        </el-table-column>
        <el-table-column prop="pending_count" label="待判" width="80" />
        <el-table-column prop="wrong_count" label="错误" width="80" />
        <el-table-column prop="ce_count" label="CE" width="70" />
        <el-table-column prop="se_count" label="SE" width="70" />
      </el-table>

      <div class="pager">
        <el-pagination
          background
          layout="total, sizes, prev, pager, next"
          :total="data.total"
          :current-page="data.page"
          :page-size="data.page_size"
          :page-sizes="[10, 20, 50]"
          @current-change="onPageChange"
          @size-change="
            (size: number) => {
              pageSize = size
              page = 1
              void load(String(route.params.id))
            }
          "
        />
      </div>
    </template>
  </section>
</template>

<style scoped>
.standings {
  min-height: 240px;
  padding-top: 8px;
}

.head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.head h2 {
  margin: 0 0 6px;
}

.meta {
  margin: 0;
  font-size: 13px;
  color: #4e5969;
}

.badges {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.state {
  margin-bottom: 12px;
}

.alert-actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}

.table {
  background: #fff;
}

.table :deep(a) {
  color: #165dff;
  text-decoration: none;
}

.username {
  margin: 0 6px;
  color: #86909c;
  font-size: 12px;
}

.problem-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  padding: 8px 16px;
}

.problem-cell {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}

.problem-label {
  font-weight: 600;
}

.attempts,
.penalty,
.first-ac {
  color: #4e5969;
}

.pager {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
</style>
