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
import OjIcon from '@/components/OjIcon.vue'
import { useRunPolling } from '@/composables/runPolling'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const auth = useAuthStore()

const loading = ref(false)
const errorMessage = ref('')
const data = ref<ContestStandingsResponse | null>(null)
const page = ref(1)
const pageSize = ref(20)

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

const { start, stop, dispose } = useRunPolling<ContestStandingsResponse>({
  fetcher: (signal) => getContestStandings(String(route.params.id), page.value, pageSize.value, { signal }),
  fastMs: 10000,
  slowMs: 30000,
  slowAfterMs: 180000,
  isTerminal: (result) => result.phase === 'ended' && !result.provisional,
  onData: (result) => {
    data.value = result
    errorMessage.value = ''
    loading.value = false
  },
  onError: (error) => {
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
    loading.value = false
    if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
      data.value = null
      stop()
    }
  },
})

function load(): void {
  loading.value = true
  errorMessage.value = ''
  start()
}

function onPageChange(value: number): void {
  page.value = value
  load()
}

watch(
  [() => route.params.id, () => auth.sessionGeneration, () => auth.user?.id],
  ([id]) => {
    if (typeof id !== 'string' || !id) return
    page.value = 1
    data.value = null
    load()
  },
  { immediate: true },
)

onBeforeUnmount(dispose)
</script>

<template>
  <section v-loading="loading" class="standings">
    <header class="head page-head oj-stagger" style="--stagger: 0">
      <div class="head-title">
        <span class="head-icon" aria-hidden="true">
          <OjIcon name="chart" :size="20" />
        </span>
        <h1 class="page-title">比赛榜单</h1>
      </div>
      <div v-if="data" class="badges">
        <el-tag :type="data.provisional ? 'warning' : 'success'">
          {{ contestSettlementLabel(data.provisional) }}
        </el-tag>
        <el-tag v-if="data.pending_count > 0" type="info" effect="plain">
          {{ data.pending_count }} 条提交待评测
        </el-tag>
        <el-tag v-if="data.unresolved_system_errors > 0" type="danger" effect="plain">
          {{ data.unresolved_system_errors }} 条提交待复核
        </el-tag>
        <el-button size="small" @click="load"><OjIcon name="rotate" :size="13" />刷新</el-button>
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
        <el-button size="small" @click="load">重试</el-button>
        <el-button size="small" @click="$router.push(`/contests/${route.params.id}`)">
          返回比赛
        </el-button>
      </div>
    </el-alert>

    <template v-if="data">
      <el-alert
        v-if="data.provisional"
        type="warning"
        :closable="false"
        class="state"
        title="还有提交待处理，排名可能更新。"
      />

      <el-table :data="data.items" empty-text="暂无榜单数据" class="oj-table oj-stagger" style="--stagger: 1">
        <el-table-column type="expand">
          <template #default="{ row }">
            <div class="problem-grid">
              <div
                v-for="item in row.problems as ContestStandingProblem[]"
                :key="item.label"
                class="problem-cell"
                :data-status="item.status"
              >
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
        <el-table-column label="排名" width="84">
          <template #default="{ row }">
            <span class="oj-rank-badge" :data-rank="row.rank">{{ row.rank }}</span>
          </template>
        </el-table-column>
        <el-table-column label="用户" min-width="190">
          <template #default="{ row }">
            <div class="user-cell">
              <router-link :to="`/users/${row.user.username}`">{{ row.user.nickname }}</router-link>
              <span class="username">@{{ row.user.username }}</span>
              <el-tag v-if="row.status === 'disabled'" size="small" type="info">禁用</el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="通过" width="84">
          <template #default="{ row }">
            <span class="solved-count">{{ row.solved }}</span>
          </template>
        </el-table-column>
        <el-table-column label="罚时" width="140">
          <template #default="{ row }">
            <span class="mono-cell">{{ formatPenaltySeconds(row.penalty_seconds) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="最后 AC" width="180">
          <template #default="{ row }">
            <span class="time-cell">{{ formatTime(row.last_ac_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="pending_count" label="待判" width="76" />
        <el-table-column prop="wrong_count" label="错误" width="76" />
        <el-table-column prop="ce_count" label="CE" width="68" />
        <el-table-column prop="se_count" label="SE" width="68" />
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
              load()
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
}

.head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.head-title {
  display: flex;
  align-items: center;
  gap: 12px;
}

.head-icon {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: 11px;
  background: var(--accent-soft);
  color: var(--accent-strong);
}

.badges {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.badges :deep(.el-button > span) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.state {
  margin-bottom: 14px;
}

.alert-actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}

.user-cell {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 8px;
}

.username {
  color: var(--muted);
  font-size: 12px;
}

.solved-count {
  font: 700 0.95rem/1 var(--mono);
  color: var(--accent-strong);
}

.mono-cell {
  font-family: var(--mono);
  font-variant-numeric: tabular-nums;
}

.time-cell {
  color: var(--muted);
  font-size: 0.85rem;
  font-variant-numeric: tabular-nums;
}

.problem-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px 16px;
}

.problem-cell {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--subtle);
  font-size: 13px;
}

.problem-label {
  font-weight: 700;
  font-family: var(--mono);
}

.attempts,
.penalty,
.first-ac {
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.pager {
  margin-top: 18px;
  display: flex;
  justify-content: flex-end;
}
</style>
