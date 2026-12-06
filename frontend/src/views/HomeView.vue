<script setup lang="ts">
import { onMounted, ref } from 'vue'

import RecentPractice from '@/components/RecentPractice.vue'
import PracticeProgress from '@/components/PracticeProgress.vue'
import SubmissionActivity from '@/components/SubmissionActivity.vue'
import { useAuthStore } from '@/stores/auth'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import { listContests, type ContestListItem } from '@/api/contests'
import { listProblems, type ProblemListItem } from '@/api/problems'

const auth = useAuthStore()
const starterProblems = ref<ProblemListItem[]>([])
const contests = ref<ContestListItem[]>([])
const readingProblems = ref(true)
const readingContests = ref(true)
const problemsFailed = ref(false)
const contestsFailed = ref(false)
const contestStart = new Intl.DateTimeFormat('zh-CN', {
  month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit',
})

async function loadStarterProblems(): Promise<void> {
  readingProblems.value = true
  problemsFailed.value = false
  try {
    const page = await listProblems({ difficulty: 'easy', page_size: 3 }, { notifyUnauthorized: false })
    starterProblems.value = page.items
  } catch {
    problemsFailed.value = true
  } finally {
    readingProblems.value = false
  }
}

async function loadContests(): Promise<void> {
  readingContests.value = true
  contestsFailed.value = false
  const pages = await Promise.allSettled([
    listContests({ phase: 'running', page_size: 3 }),
    listContests({ phase: 'upcoming', page_size: 3 }),
  ])
  contests.value = pages.flatMap((result) =>
    result.status === 'fulfilled' ? result.value.items : [],
  ).slice(0, 3)
  contestsFailed.value = pages.some((result) => result.status === 'rejected')
  readingContests.value = false
}

onMounted(() => {
  void loadStarterProblems()
  void loadContests()
})
</script>

<template>
  <div class="home">
    <section class="home-hero">
      <div class="hero-intro">
        <h1>从一道题开始<br />练习编程</h1>
        <p>在题库里选一道题，在线写代码，提交后就能看到评测结果。</p>
        <div class="hero-actions">
          <router-link to="/problems" class="oj-button oj-button--primary hero-primary">进入题库</router-link>
          <router-link to="/contests" class="hero-link">浏览比赛</router-link>
        </div>
      </div>

      <RecentPractice v-if="auth.isAuthenticated" compact />
      <section v-else class="starter" aria-labelledby="starter-title" :aria-busy="readingProblems">
        <div class="starter-head">
          <h2 id="starter-title">入门练习</h2>
          <span>简单</span>
        </div>
        <LoadingSkeleton v-if="readingProblems" label="正在加载题目" />
        <div v-else-if="problemsFailed" class="starter-state" role="status">
          <span>暂时无法读取题目。</span>
          <button type="button" class="text-button" @click="loadStarterProblems">重试</button>
        </div>
        <ul v-else-if="starterProblems.length" class="starter-list">
          <li v-for="problem in starterProblems" :key="problem.id">
            <router-link :to="{ name: 'problem-detail', params: { slug: problem.slug } }">
              <span class="problem-id">#{{ problem.id }}</span>
              <strong>{{ problem.title }}</strong>
              <span class="starter-go" aria-hidden="true">↗</span>
            </router-link>
          </li>
        </ul>
        <p v-else class="starter-state">暂无入门题目，可以到题库浏览其他题目。</p>
      </section>
    </section>

    <div v-if="auth.isAuthenticated" class="home-practice">
      <PracticeProgress />
      <SubmissionActivity />
    </div>

    <section class="home-contests" aria-labelledby="recent-contests" :aria-busy="readingContests">
      <div class="contests-head">
        <h2 id="recent-contests">近期比赛</h2>
        <router-link to="/contests">全部比赛</router-link>
      </div>
      <div class="contest-content">
        <LoadingSkeleton v-if="readingContests" label="正在加载比赛" />
        <template v-else>
          <ul v-if="contests.length" class="contest-list">
            <li v-for="contest in contests" :key="contest.id">
              <router-link :to="{ name: 'contest-detail', params: { id: contest.id } }">
                <span class="contest-phase" :class="{ live: contest.phase === 'running' }">
                  {{ contest.phase === 'running' ? '进行中' : '即将开始' }}
                </span>
                <strong>{{ contest.title }}</strong>
                <time :datetime="contest.start_at">{{ contestStart.format(new Date(contest.start_at)) }}</time>
              </router-link>
            </li>
          </ul>
          <div v-if="contestsFailed" class="contest-state" role="status">
            <span>部分比赛信息暂不可用。</span>
            <button type="button" class="text-button" @click="loadContests">重试</button>
          </div>
          <p v-else-if="!contests.length" class="contest-state">暂时没有即将开始或正在进行的比赛。</p>
        </template>
      </div>
    </section>
  </div>
</template>

<style scoped>
.home {
  display: grid;
  gap: clamp(32px, 5vw, 56px);
}

.home-practice { display: grid; gap: 12px; min-width: 0; }
.home-practice > * { min-width: 0; }
.home-hero {
  display: grid;
  gap: 28px 40px;
  align-items: center;
  padding: clamp(24px, 5vw, 64px);
  border-radius: 18px;
  background: #173d33;
  color: #f2f8ef;
}

.hero-intro h1 {
  margin: 0;
  font-size: clamp(2rem, 5.8vw, 4.125rem);
  line-height: 1.13;
  letter-spacing: -0.055em;
}

.hero-intro p {
  max-width: 29rem;
  margin: 20px 0 0;
  color: #d4e7da;
  line-height: 1.8;
}

.hero-actions {
  display: flex;
  align-items: center;
  gap: 24px;
  margin-top: 28px;
}

.hero-primary {
  --accent: #d6ebcc;
  --accent-strong: #eaf5e5;
  --on-accent: #183b30;
}

.hero-link {
  color: #e2f2e6;
  font-weight: 650;
  text-underline-offset: 5px;
}

.starter {
  min-width: 0;
  border-radius: 12px;
  background: var(--surface);
  color: var(--ink);
  box-shadow: var(--shadow-sm);
}

.starter-head,
.starter-list a,
.contest-list a {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 20px;
}

.starter-head {
  justify-content: space-between;
  border-bottom: 1px solid var(--line);
}

.starter-head h2 {
  margin: 0;
  font-size: 1rem;
}

.starter-head > span,
.problem-id,
.contest-list time {
  color: var(--muted);
  font-size: 0.8125rem;
}

.problem-id {
  font-family: var(--mono);
}

.starter-list,
.contest-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.starter-list li + li,
.contest-list li + li {
  border-top: 1px solid var(--line);
}

.starter-list a,
.contest-list a {
  color: var(--ink);
  text-decoration: none;
}

.starter-list a:hover,
.contest-list a:hover {
  background: var(--accent-soft);
}

.starter-list a:focus-visible,
.contest-list a:focus-visible {
  outline-offset: -3px;
}

.starter-list a strong,
.contest-list a strong {
  overflow-wrap: anywhere;
}

.starter-go {
  margin-left: auto;
  color: var(--accent);
}

.contests-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.contests-head h2 {
  margin: 0;
  font-size: 1.5rem;
  letter-spacing: -0.035em;
}

.contests-head a {
  font-size: 0.875rem;
  font-weight: 650;
  text-underline-offset: 3px;
}

.contest-content {
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}

.contest-phase {
  flex: none;
  color: var(--muted);
  font-size: 0.8125rem;
}

.contest-phase.live {
  color: var(--accent);
  font-weight: 700;
}

.contest-list time {
  margin-left: auto;
}

.starter-state,
.contest-state {
  margin: 0;
  padding: 16px 20px;
  color: var(--muted);
  font-size: 0.875rem;
}

.text-button {
  border: 0;
  padding: 0 6px;
  background: transparent;
  color: var(--accent);
  cursor: pointer;
  text-decoration: underline;
}

@media (min-width: 780px) {
  .home-hero {
    grid-template-columns: minmax(0, 1.13fr) minmax(0, 0.87fr);
    min-height: 290px;
  }
}

@media (max-width: 520px) {
  .contest-list a {
    display: grid;
    grid-template-columns: auto 1fr;
    gap: 4px 12px;
  }

  .contest-list time {
    grid-column: 2;
    margin: 0;
  }
}
</style>
