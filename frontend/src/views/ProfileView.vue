<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { ApiError } from '@/api/http'
import { getMyProfile, type MeResponse, type PublicProfile } from '@/api/auth'
import {
  getPublicProfile,
  getSolvedProblems,
  type SolvedProblemItem,
} from '@/api/users'
import { useAuthStore } from '@/stores/auth'
import SubmissionActivity from '@/components/SubmissionActivity.vue'
import RecentPractice from '@/components/RecentPractice.vue'

import { useLatestRead } from '@/composables/latestRead'

const route = useRoute()
const store = useAuthStore()

const loading = ref(true)
const errorMessage = ref('')
const profile = ref<PublicProfile | null>(null)
const myProfile = ref<MeResponse | null>(null)
const solved = ref<SolvedProblemItem[]>([])
const ownStats = ref<PublicProfile['stats'] | null>(null)

const username = computed(() => {
  const param = route.params.username
  if (typeof param === 'string' && param) return param
  return store.user?.username ?? ''
})

const hasUsernameParam = computed(() => {
  const param = route.params.username
  return typeof param === 'string' && param.length > 0
})

// 只有“我的”页面走 /users/me；/users/:username 始终按公共入口资格处理（管理员目标同样 404）
const isAdminSelf = computed(
  () =>
    !hasUsernameParam.value &&
    store.user?.role === 'admin' &&
    username.value === store.user?.username,
)

const isSelf = computed(() => profile.value?.user.username === store.user?.username)

function formatTime(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

const profileRead = useLatestRead()

async function load(name: string): Promise<void> {
  const session = store.sessionGeneration
  const { current, options } = profileRead.begin(() =>
    session === store.sessionGeneration && name === username.value,
  )
  loading.value = !!name
  errorMessage.value = ''
  profile.value = null
  myProfile.value = null
  solved.value = []
  ownStats.value = null
  if (!name) return
  try {
    if (isAdminSelf.value) {
      // 公共个人页/统计/已通过列表对管理员统一 404，管理员自视图走 /users/me
      const me = await getMyProfile(options)
      if (!current()) return
      myProfile.value = me
      ownStats.value = me.own_stats
      return
    }
    const [publicProfile, solvedProblems] = await Promise.all([
      getPublicProfile(name, options),
      getSolvedProblems(name, options),
    ])
    if (!current()) return
    profile.value = publicProfile
    solved.value = solvedProblems.items
    if (store.isAuthenticated && name === store.user?.username) {
      const me = await getMyProfile(options)
      if (current()) ownStats.value = me.own_stats
    }
  } catch (error) {
    if (!current()) return
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    if (current()) loading.value = false
  }
}

watch(
  [username, () => store.sessionGeneration],
  ([name]) => void load(name),
  { immediate: true },
)
</script>

<template>
  <section v-loading="loading" class="profile">
    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    />

    <template v-else-if="myProfile">
      <header class="head">
        <div class="who">
          <h1 class="page-title">{{ myProfile.user.nickname }}</h1>
          <p class="username">@{{ myProfile.user.username }}</p>
          <p class="joined">加入于 {{ formatTime(myProfile.user.created_at) }}</p>
        </div>
        <div class="head-actions">
          <router-link class="oj-button" :to="{ name: 'study-lists' }">我的题单</router-link>
          <router-link class="oj-button" :to="{ name: 'settings' }">账号设置</router-link>
          <router-link
            class="oj-button oj-button--primary"
            :to="{ name: 'submissions', query: { mine: '1' } }"
          >
            查看测试提交
          </router-link>
        </div>
      </header>

      <el-alert
        type="info"
        :closable="false"
        title="管理员提交仅用于测试，保留本人记录和评测详情，不计入公开记录或榜单。"
        class="state"
      />

      <SubmissionActivity />
      <RecentPractice />

      <h3>本人统计</h3>
      <el-alert
        type="info"
        :closable="false"
        title="这里也统计比赛提交。练习榜只统计公开练习题。"
      />
      <div class="stats-grid">
        <el-card shadow="never" class="stat">
          <p class="stat-label">通过题目</p>
          <p class="stat-value">{{ myProfile.own_stats.practice_solved }}</p>
        </el-card>
        <el-card shadow="never" class="stat">
          <p class="stat-label">全部提交</p>
          <p class="stat-value">{{ myProfile.own_stats.practice_submissions }}</p>
        </el-card>
        <el-card shadow="never" class="stat">
          <p class="stat-label">通过次数</p>
          <p class="stat-value">{{ myProfile.own_stats.practice_accepted }}</p>
        </el-card>
        <el-card shadow="never" class="stat">
          <p class="stat-label">最近通过</p>
          <p class="stat-value small">{{ formatTime(myProfile.own_stats.last_ac_at) }}</p>
        </el-card>
      </div>
    </template>

    <template v-else-if="profile">
      <header class="head">
        <div class="who">
          <h1 class="page-title">{{ profile.user.nickname }}</h1>
          <p class="username">@{{ profile.user.username }}</p>
          <p class="joined">加入于 {{ formatTime(profile.user.created_at) }}</p>
        </div>
        <div class="head-actions">
          <router-link v-if="!hasUsernameParam" class="oj-button" :to="{ name: 'study-lists' }">我的题单</router-link>
          <router-link v-if="isSelf" class="oj-button" :to="{ name: 'settings' }">
            账号设置
          </router-link>
          <router-link
            class="oj-button oj-button--primary"
            :to="{ name: 'submissions', query: { username: profile.user.username } }"
          >
            查看提交
          </router-link>
        </div>
      </header>

      <SubmissionActivity v-if="!hasUsernameParam" />
      <RecentPractice v-if="!hasUsernameParam" />

      <h3>公开练习统计</h3>
      <div class="stats-grid">
        <el-card shadow="never" class="stat">
          <p class="stat-label">通过题目</p>
          <p class="stat-value">{{ profile.stats.practice_solved }}</p>
        </el-card>
        <el-card shadow="never" class="stat">
          <p class="stat-label">练习提交</p>
          <p class="stat-value">{{ profile.stats.practice_submissions }}</p>
        </el-card>
        <el-card shadow="never" class="stat">
          <p class="stat-label">通过次数</p>
          <p class="stat-value">{{ profile.stats.practice_accepted }}</p>
        </el-card>
        <el-card shadow="never" class="stat">
          <p class="stat-label">最近通过</p>
          <p class="stat-value small">{{ formatTime(profile.stats.last_ac_at) }}</p>
        </el-card>
      </div>

      <template v-if="isSelf && ownStats">
        <h3>我的全部提交</h3>
        <el-alert
          type="info"
          :closable="false"
          title="这里也统计比赛提交。练习榜只统计公开练习题。"
        />
        <div class="stats-grid">
          <el-card shadow="never" class="stat">
            <p class="stat-label">通过题目</p>
            <p class="stat-value">{{ ownStats.practice_solved }}</p>
          </el-card>
          <el-card shadow="never" class="stat">
            <p class="stat-label">全部提交</p>
            <p class="stat-value">{{ ownStats.practice_submissions }}</p>
          </el-card>
          <el-card shadow="never" class="stat">
            <p class="stat-label">通过次数</p>
            <p class="stat-value">{{ ownStats.practice_accepted }}</p>
          </el-card>
          <el-card shadow="never" class="stat">
            <p class="stat-label">最近通过</p>
            <p class="stat-value small">{{ formatTime(ownStats.last_ac_at) }}</p>
          </el-card>
        </div>
      </template>

      <h3>已通过题目（{{ solved.length }}）</h3>
      <el-table :data="solved" empty-text="还没有公开练习通过记录" class="table oj-table">
        <el-table-column label="题目">
          <template #default="{ row }">
            <router-link :to="`/problems/${row.slug}`">{{ row.title }}</router-link>
          </template>
        </el-table-column>
        <el-table-column label="首次通过时间" width="200">
          <template #default="{ row }">{{ formatTime(row.first_ac_at) }}</template>
        </el-table-column>
        <el-table-column prop="slug" label="Slug" width="180" />
      </el-table>
    </template>
  </section>
</template>

<style scoped>
.profile {
  min-height: 240px;
}

.head-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.head-actions .oj-button {
  inline-size: 7.5rem;
  padding-inline: 8px;
}

@media (max-width: 480px) {
  .head-actions .oj-button {
    inline-size: 6.25rem;
    padding-inline: 6px;
  }
}

.head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
  padding: clamp(16px, 3vw, 24px);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}

.who h1 {
  margin: 0 0 6px;
}

.username,
.joined {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
}

h3 {
  margin: 24px 0 10px;
  font-size: 16px;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
}

.stats-grid :deep(.el-card) {
  --el-card-border-color: var(--line);
  --el-card-padding: 16px;
  box-shadow: none;
}

.stat-label {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
}

.stat-value {
  margin: 6px 0 0;
  font-size: 26px;
  font-weight: 600;
  font-family: var(--mono);
}

.stat-value.small {
  font-size: 14px;
  font-weight: 400;
  font-family: inherit;
}

.state {
  margin-bottom: 12px;
}

.table {
  background: #fff;
}

.table :deep(a) {
  color: #165dff;
  text-decoration: none;
}
</style>
