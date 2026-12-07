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
            <p class="username">@{{ myProfile.user.username }}</p>
            <p class="joined">加入于 {{ formatTime(myProfile.user.created_at) }}</p>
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

      <el-alert
        type="info"
        :closable="false"
        title="管理员提交仅用于测试，保留本人记录和评测详情，不计入公开记录或榜单。"
        class="state"
      />

      <SubmissionActivity class="oj-stagger" style="--stagger: 1" />
      <RecentPractice class="oj-stagger" style="--stagger: 2" />

      <h3 class="section-heading">
        <OjIcon name="chart" :size="16" />
        <span>本人统计</span>
      </h3>
      <el-alert
        type="info"
        :closable="false"
        title="这里也统计比赛提交。练习榜只统计公开练习题。"
        class="state"
      />
      <div class="stats-grid">
        <el-card shadow="never" class="stat oj-card-interactive">
          <p class="stat-label">通过题目</p>
          <p class="stat-value"><AnimatedNumber :value="myProfile.own_stats.practice_solved" /></p>
        </el-card>
        <el-card shadow="never" class="stat oj-card-interactive">
          <p class="stat-label">全部提交</p>
          <p class="stat-value"><AnimatedNumber :value="myProfile.own_stats.practice_submissions" /></p>
        </el-card>
        <el-card shadow="never" class="stat oj-card-interactive">
          <p class="stat-label">通过次数</p>
          <p class="stat-value"><AnimatedNumber :value="myProfile.own_stats.practice_accepted" /></p>
        </el-card>
        <el-card shadow="never" class="stat oj-card-interactive">
          <p class="stat-label">最近通过</p>
          <p class="stat-value small">{{ formatTime(myProfile.own_stats.last_ac_at) }}</p>
        </el-card>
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
            <p class="username">@{{ profile.user.username }}</p>
            <p class="joined">加入于 {{ formatTime(profile.user.created_at) }}</p>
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

      <h3 class="section-heading">
        <OjIcon name="trophy" :size="16" />
        <span>公开练习统计</span>
      </h3>
      <div class="stats-grid">
        <el-card shadow="never" class="stat oj-card-interactive">
          <p class="stat-label">通过题目</p>
          <p class="stat-value"><AnimatedNumber :value="profile.stats.practice_solved" /></p>
        </el-card>
        <el-card shadow="never" class="stat oj-card-interactive">
          <p class="stat-label">练习提交</p>
          <p class="stat-value"><AnimatedNumber :value="profile.stats.practice_submissions" /></p>
        </el-card>
        <el-card shadow="never" class="stat oj-card-interactive">
          <p class="stat-label">通过次数</p>
          <p class="stat-value"><AnimatedNumber :value="profile.stats.practice_accepted" /></p>
        </el-card>
        <el-card shadow="never" class="stat oj-card-interactive">
          <p class="stat-label">最近通过</p>
          <p class="stat-value small">{{ formatTime(profile.stats.last_ac_at) }}</p>
        </el-card>
      </div>

      <template v-if="isSelf && ownStats">
        <h3 class="section-heading">
          <OjIcon name="chart" :size="16" />
          <span>我的全部提交</span>
        </h3>
        <el-alert
          type="info"
          :closable="false"
          title="这里也统计比赛提交。练习榜只统计公开练习题。"
          class="state"
        />
        <div class="stats-grid">
          <el-card shadow="never" class="stat oj-card-interactive">
            <p class="stat-label">通过题目</p>
            <p class="stat-value"><AnimatedNumber :value="ownStats.practice_solved" /></p>
          </el-card>
          <el-card shadow="never" class="stat oj-card-interactive">
            <p class="stat-label">全部提交</p>
            <p class="stat-value"><AnimatedNumber :value="ownStats.practice_submissions" /></p>
          </el-card>
          <el-card shadow="never" class="stat oj-card-interactive">
            <p class="stat-label">通过次数</p>
            <p class="stat-value"><AnimatedNumber :value="ownStats.practice_accepted" /></p>
          </el-card>
          <el-card shadow="never" class="stat oj-card-interactive">
            <p class="stat-label">最近通过</p>
            <p class="stat-value small">{{ formatTime(ownStats.last_ac_at) }}</p>
          </el-card>
        </div>
      </template>

      <h3 class="section-heading">
        <OjIcon name="check-circle" :size="16" />
        <span>已通过题目（{{ solved.length }}）</span>
      </h3>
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
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  padding: clamp(18px, 3vw, 26px);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
  margin-bottom: 18px;
}

.who-wrap {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
}

.profile-avatar {
  display: grid;
  place-items: center;
  width: 58px;
  height: 58px;
  border-radius: 16px;
  background: linear-gradient(135deg, var(--accent), var(--accent-strong));
  color: var(--on-accent);
  font-size: 1.5rem;
  font-weight: 800;
  box-shadow: 0 6px 16px var(--accent-glow);
  flex-shrink: 0;
}

.who h1 {
  margin: 0 0 4px;
}

.username,
.joined {
  margin: 0;
  color: var(--muted);
  font-size: 0.8125rem;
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
  padding: 2px 9px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--subtle);
  color: var(--ink-secondary);
  font-size: 0.78rem;
  text-decoration: none;
  max-width: 100%;
  overflow-wrap: anywhere;
}

.who-pill.link:hover {
  border-color: var(--accent);
  color: var(--accent-strong);
}

.bio-text {
  margin: 8px 0 0;
  color: var(--ink-secondary);
  font-size: 0.88rem;
  line-height: 1.5;
  max-width: 60ch;
}

.section-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 26px 0 12px;
  font-size: 1.02rem;
  font-weight: 750;
  color: var(--ink);
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
}

.stats-grid :deep(.el-card) {
  --el-card-border-color: var(--line);
  --el-card-padding: 16px;
  border-top: 2px solid var(--accent);
}

.stat-label {
  margin: 0;
  color: var(--muted);
  font-size: 0.8125rem;
  font-weight: 600;
}

.stat-value {
  margin: 8px 0 0;
  font-size: 1.65rem;
  font-weight: 750;
  font-family: var(--mono);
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
  font-size: 0.85rem;
  font-variant-numeric: tabular-nums;
}
</style>
