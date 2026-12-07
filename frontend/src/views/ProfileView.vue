<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { getMyProfile, type MeResponse, type PublicProfile } from '@/api/auth'
import { ApiError } from '@/api/http'
import {
  getPublicProfile,
  getSolvedProblems,
  type SolvedProblemItem,
} from '@/api/users'
import AnimatedNumber from '@/components/AnimatedNumber.vue'
import OjIcon from '@/components/OjIcon.vue'
import RecentPractice from '@/components/RecentPractice.vue'
import SubmissionActivity from '@/components/SubmissionActivity.vue'
import { avatarInitial, avatarStyle } from '@/composables/avatar'
import { useLatestRead } from '@/composables/latestRead'
import { useAuthStore } from '@/stores/auth'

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

function safeWebsiteHref(value: string | null | undefined): string | null {
  if (!value) return null
  const trimmed = value.trim()
  return /^https?:\/\/\S+$/i.test(trimmed) ? trimmed : null
}

const dateTimeFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'short', timeStyle: 'medium', hour12: false })

function formatTime(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : dateTimeFormat.format(date)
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
      <header class="head oj-stagger" style="--stagger: 0">
        <div class="who-wrap">
          <span
            class="profile-avatar"
            :style="avatarStyle(myProfile.user.avatar_color)"
            aria-hidden="true"
          >
            {{ avatarInitial(myProfile.user.nickname || myProfile.user.username) }}
          </span>
          <div class="who">
            <h1 class="page-title">{{ myProfile.user.nickname }}</h1>
            <p class="identity-meta">
              <span>@{{ myProfile.user.username }}</span>
              <span aria-hidden="true">·</span>
              <span class="joined">加入于 {{ formatTime(myProfile.user.created_at) }}</span>
            </p>
            <div
              v-if="myProfile.user.organization || myProfile.user.default_language || safeWebsiteHref(myProfile.user.website)"
              class="who-pills"
            >
              <span v-if="myProfile.user.organization" class="who-pill">{{ myProfile.user.organization }}</span>
              <span v-if="myProfile.user.default_language" class="who-pill">偏好语言：{{ myProfile.user.default_language }}</span>
              <a
                v-if="safeWebsiteHref(myProfile.user.website)"
                class="who-pill link"
                :href="safeWebsiteHref(myProfile.user.website)!"
                target="_blank"
                rel="noopener noreferrer"
              >
                <span>{{ myProfile.user.website }}</span>
                <OjIcon name="arrow-up-right" :size="12" />
              </a>
            </div>
            <p v-if="myProfile.user.bio" class="bio-text">{{ myProfile.user.bio }}</p>
            <p class="section-note admin-note">管理员提交仅用于测试，保留本人记录和评测详情，不计入公开记录或榜单。</p>
          </div>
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

      <SubmissionActivity class="oj-stagger" style="--stagger: 1" />
      <RecentPractice class="oj-stagger" style="--stagger: 2" />

      <div class="section-head-row">
        <h2 class="section-heading">本人统计</h2>
        <span class="section-note">这里也统计比赛提交，练习榜只统计公开练习题。</span>
      </div>
      <div class="metric-strip">
        <div class="metric-cell">
          <p class="stat-label">通过题目</p>
          <p class="stat-value"><AnimatedNumber :value="myProfile.own_stats.practice_solved" /></p>
        </div>
        <div class="metric-cell">
          <p class="stat-label">全部提交</p>
          <p class="stat-value"><AnimatedNumber :value="myProfile.own_stats.practice_submissions" /></p>
        </div>
        <div class="metric-cell">
          <p class="stat-label">通过次数</p>
          <p class="stat-value"><AnimatedNumber :value="myProfile.own_stats.practice_accepted" /></p>
        </div>
        <div class="metric-cell">
          <p class="stat-label">最近通过</p>
          <p class="stat-value small">{{ formatTime(myProfile.own_stats.last_ac_at) }}</p>
        </div>
      </div>
    </template>

    <template v-else-if="profile">
      <header class="head oj-stagger" style="--stagger: 0">
        <div class="who-wrap">
          <span
            class="profile-avatar"
            :style="avatarStyle(profile.user.avatar_color)"
            aria-hidden="true"
          >
            {{ avatarInitial(profile.user.nickname || profile.user.username) }}
          </span>
          <div class="who">
            <h1 class="page-title">{{ profile.user.nickname }}</h1>
            <p class="identity-meta">
              <span>@{{ profile.user.username }}</span>
              <span aria-hidden="true">·</span>
              <span class="joined">加入于 {{ formatTime(profile.user.created_at) }}</span>
            </p>
            <div
              v-if="profile.user.organization || profile.user.default_language || safeWebsiteHref(profile.user.website)"
              class="who-pills"
            >
              <span v-if="profile.user.organization" class="who-pill">{{ profile.user.organization }}</span>
              <span v-if="profile.user.default_language" class="who-pill">偏好语言：{{ profile.user.default_language }}</span>
              <a
                v-if="safeWebsiteHref(profile.user.website)"
                class="who-pill link"
                :href="safeWebsiteHref(profile.user.website)!"
                target="_blank"
                rel="noopener noreferrer"
              >
                <span>{{ profile.user.website }}</span>
                <OjIcon name="arrow-up-right" :size="12" />
              </a>
            </div>
            <p v-if="profile.user.bio" class="bio-text">{{ profile.user.bio }}</p>
          </div>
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

      <SubmissionActivity v-if="!hasUsernameParam" class="oj-stagger" style="--stagger: 1" />
      <RecentPractice v-if="!hasUsernameParam" class="oj-stagger" style="--stagger: 2" />

      <div class="section-head-row">
        <h2 class="section-heading">公开练习统计</h2>
      </div>
      <div class="metric-strip">
        <div class="metric-cell">
          <p class="stat-label">通过题目</p>
          <p class="stat-value"><AnimatedNumber :value="profile.stats.practice_solved" /></p>
        </div>
        <div class="metric-cell">
          <p class="stat-label">练习提交</p>
          <p class="stat-value"><AnimatedNumber :value="profile.stats.practice_submissions" /></p>
        </div>
        <div class="metric-cell">
          <p class="stat-label">通过次数</p>
          <p class="stat-value"><AnimatedNumber :value="profile.stats.practice_accepted" /></p>
        </div>
        <div class="metric-cell">
          <p class="stat-label">最近通过</p>
          <p class="stat-value small">{{ formatTime(profile.stats.last_ac_at) }}</p>
        </div>
      </div>

      <template v-if="isSelf && ownStats">
        <div class="section-head-row">
          <h2 class="section-heading">我的全部提交</h2>
          <span class="section-note">这里也统计比赛提交，练习榜只统计公开练习题。</span>
        </div>
        <div class="metric-strip">
          <div class="metric-cell">
            <p class="stat-label">通过题目</p>
            <p class="stat-value"><AnimatedNumber :value="ownStats.practice_solved" /></p>
          </div>
          <div class="metric-cell">
            <p class="stat-label">全部提交</p>
            <p class="stat-value"><AnimatedNumber :value="ownStats.practice_submissions" /></p>
          </div>
          <div class="metric-cell">
            <p class="stat-label">通过次数</p>
            <p class="stat-value"><AnimatedNumber :value="ownStats.practice_accepted" /></p>
          </div>
          <div class="metric-cell">
            <p class="stat-label">最近通过</p>
            <p class="stat-value small">{{ formatTime(ownStats.last_ac_at) }}</p>
          </div>
        </div>
      </template>

      <div class="section-head-row">
        <h2 class="section-heading">已通过题目（{{ solved.length }}）</h2>
      </div>
      <el-table :data="solved" empty-text="还没有公开练习通过记录" class="table oj-table">
        <el-table-column label="题目">
          <template #default="{ row }">
            <router-link :to="`/problems/${row.slug}`">{{ row.title }}</router-link>
          </template>
        </el-table-column>
        <el-table-column label="首次通过时间" width="200">
          <template #default="{ row }">
            <span class="time-cell">{{ formatTime(row.first_ac_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="slug" label="标识" width="180" />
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

.head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
  padding: 20px 24px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  margin-bottom: 18px;
}

.who-wrap {
  display: flex;
  align-items: flex-start;
  gap: 16px;
  min-width: 0;
}

.profile-avatar {
  display: grid;
  place-items: center;
  width: 52px;
  height: 52px;
  border-radius: 10px;
  background: var(--btn-primary-bg);
  color: var(--on-accent);
  font-size: 1.35rem;
  font-weight: 700;
  box-shadow: none;
  flex-shrink: 0;
}

.who h1 {
  margin: 0 0 4px;
}

.identity-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0;
  color: var(--muted);
  font-size: 0.8125rem;
}

.joined {
  font-variant-numeric: tabular-nums;
}

.who-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.who-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--line);
  background: var(--subtle);
  color: var(--ink-secondary);
  font-size: 0.78rem;
  text-decoration: none;
  max-width: 100%;
  overflow-wrap: anywhere;
}

.who-pill.link:hover {
  border-color: var(--line-strong);
  color: var(--accent-strong);
}

.bio-text {
  margin: 8px 0 0;
  color: var(--ink-secondary);
  font-size: 0.875rem;
  line-height: 1.5;
  max-width: 60ch;
}

.admin-note {
  margin: 8px 0 0;
}

.section-head-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 12px;
  margin: 22px 0 10px;
}

.section-heading {
  margin: 0;
  font-size: 1rem;
  font-weight: 650;
  color: var(--ink);
}

.section-note {
  font-size: 0.84rem;
  color: var(--muted);
}

.metric-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}

.metric-cell {
  padding: 15px 18px;
}

.metric-cell + .metric-cell {
  border-left: 1px solid var(--line);
}

.stat-label {
  margin: 0;
  color: var(--muted);
  font-size: 0.84rem;
  font-weight: 500;
}

.stat-value {
  margin: 6px 0 0;
  font-size: 1.45rem;
  font-weight: 600;
  font-family: var(--mono);
  font-variant-numeric: tabular-nums;
  color: var(--ink);
}

.stat-value.small {
  font-size: 0.875rem;
  font-weight: 500;
  font-family: inherit;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.state {
  margin-bottom: 14px;
}

.time-cell {
  color: var(--muted);
  font-size: 0.84rem;
  font-variant-numeric: tabular-nums;
}

@media (max-width: 720px) {
  .metric-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .metric-cell:nth-child(odd) {
    border-left: 0;
  }

  .metric-cell:nth-child(n + 3) {
    border-top: 1px solid var(--line);
  }
}
</style>
