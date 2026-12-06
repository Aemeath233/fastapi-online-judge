<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { listContests, type ContestListItem } from '@/api/contests'
import { DIFFICULTY_LABELS, listProblems, type ProblemListItem } from '@/api/problems'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import OjIcon from '@/components/OjIcon.vue'
import PracticeProgress from '@/components/PracticeProgress.vue'
import RecentPractice from '@/components/RecentPractice.vue'
import SubmissionActivity from '@/components/SubmissionActivity.vue'
import { useAuthStore } from '@/stores/auth'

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
    <section class="home-hero oj-stagger" style="--stagger: 0">
      <div class="hero-glow hero-glow--a" aria-hidden="true" />
      <div class="hero-glow hero-glow--b" aria-hidden="true" />
      <div class="hero-grid-bg" aria-hidden="true" />

      <div class="hero-intro">
        <span class="hero-pill">
          <OjIcon name="sparkles" :size="13" />
          <span>在线编程 · 实时沙箱评测</span>
        </span>
        <h1>从一道题开始<br />练习编程</h1>
        <p>在题库里选一道题，在线写代码，提交后就能看到评测结果。</p>
        <div class="hero-actions">
          <router-link to="/problems" class="oj-button oj-button--primary hero-primary">
            <span>进入题库</span>
            <OjIcon name="arrow-up-right" :size="16" class="hero-cta-arrow" />
          </router-link>
          <router-link to="/contests" class="hero-link">
            <OjIcon name="trophy" :size="15" />
            <span>浏览比赛</span>
          </router-link>
        </div>
      </div>

      <RecentPractice v-if="auth.isAuthenticated" compact class="hero-card oj-stagger" style="--stagger: 1" />
      <section v-else class="starter hero-card oj-stagger" style="--stagger: 1" aria-labelledby="starter-title" :aria-busy="readingProblems">
        <div class="starter-head">
          <div class="starter-title-wrap">
            <span class="starter-icon" aria-hidden="true">
              <OjIcon name="flame" :size="15" />
            </span>
            <h2 id="starter-title">入门练习</h2>
          </div>
          <span class="starter-badge">简单</span>
        </div>
        <LoadingSkeleton v-if="readingProblems" label="正在加载题目" :rows="3" />
        <div v-else-if="problemsFailed" class="starter-state" role="status">
          <span>暂时无法读取题目。</span>
          <button type="button" class="text-button" @click="loadStarterProblems">重试</button>
        </div>
        <ul v-else-if="starterProblems.length" class="starter-list">
          <li v-for="(problem, index) in starterProblems" :key="problem.id" class="oj-stagger" :style="{ '--stagger': index + 2 }">
            <router-link :to="{ name: 'problem-detail', params: { slug: problem.slug } }">
              <span class="problem-id">#{{ problem.id }}</span>
              <span class="problem-info">
                <strong>{{ problem.title }}</strong>
                <span class="starter-diff" :class="problem.difficulty">{{ DIFFICULTY_LABELS[problem.difficulty] }}</span>
              </span>
              <span class="starter-go" aria-hidden="true">
                <OjIcon name="arrow-up-right" :size="15" />
              </span>
            </router-link>
          </li>
        </ul>
        <p v-else class="starter-state">暂无入门题目，可以到题库浏览其他题目。</p>
      </section>
    </section>

    <div v-if="auth.isAuthenticated" class="home-practice oj-stagger" style="--stagger: 2">
      <PracticeProgress />
      <SubmissionActivity />
    </div>

    <section class="home-contests oj-stagger" style="--stagger: 3" aria-labelledby="recent-contests" :aria-busy="readingContests">
      <div class="contests-head">
        <div class="contests-title-wrap">
          <span class="section-icon" aria-hidden="true">
            <OjIcon name="trophy" :size="17" />
          </span>
          <h2 id="recent-contests">近期比赛</h2>
        </div>
        <router-link to="/contests" class="all-contests-link">
          <span>全部比赛</span>
          <OjIcon name="arrow-up-right" :size="14" />
        </router-link>
      </div>
      <div class="contest-content">
        <LoadingSkeleton v-if="readingContests" label="正在加载比赛" :rows="3" />
        <template v-else>
          <ul v-if="contests.length" class="contest-list">
            <li v-for="(contest, index) in contests" :key="contest.id" class="oj-stagger" :style="{ '--stagger': index + 3 }">
              <router-link :to="{ name: 'contest-detail', params: { id: contest.id } }">
                <span class="contest-phase" :class="{ live: contest.phase === 'running' }">
                  <span v-if="contest.phase === 'running'" class="live-dot" aria-hidden="true" />
                  <OjIcon v-else name="clock" :size="13" />
                  <span>{{ contest.phase === 'running' ? '进行中' : '即将开始' }}</span>
                </span>
                <strong class="contest-title">{{ contest.title }}</strong>
                <time :datetime="contest.start_at">
                  {{ contestStart.format(new Date(contest.start_at)) }}
                </time>
                <span class="contest-go" aria-hidden="true">
                  <OjIcon name="arrow-up-right" :size="15" />
                </span>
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
  gap: clamp(28px, 4.5vw, 44px);
}

.home-practice {
  display: grid;
  gap: 18px;
  min-width: 0;
}

.home-practice > * {
  min-width: 0;
}

@media (min-width: 960px) {
  .home-practice {
    grid-template-columns: minmax(280px, 0.85fr) minmax(0, 1.45fr);
    align-items: stretch;
  }
}

.home-hero {
  position: relative;
  overflow: hidden;
  display: grid;
  gap: 28px 40px;
  align-items: center;
  padding: clamp(24px, 4.5vw, 56px);
  border-radius: var(--radius-lg);
  background: linear-gradient(135deg, #0c4a6e 0%, #0284c7 56%, #0369a1 100%);
  color: #f8fafc;
  box-shadow: var(--shadow-lg);
}

:global(:root[data-theme='dark']) .home-hero {
  background: linear-gradient(135deg, #0f1d2c 0%, #10324c 58%, #132a40 100%);
  border: 1px solid var(--line);
}

.hero-glow {
  position: absolute;
  border-radius: 50%;
  pointer-events: none;
  filter: blur(48px);
  animation: oj-ambient-drift 11s ease-in-out infinite;
}

.hero-glow--a {
  width: 320px;
  height: 320px;
  top: -110px;
  right: 12%;
  background: rgb(125 211 252 / 24%);
}

.hero-glow--b {
  width: 260px;
  height: 260px;
  bottom: -100px;
  left: -40px;
  background: rgb(56 189 248 / 18%);
  animation-delay: -5.5s;
}

.hero-grid-bg {
  position: absolute;
  inset: 0;
  pointer-events: none;
  opacity: 0.14;
  background-image: radial-gradient(rgb(255 255 255 / 45%) 1px, transparent 1px);
  background-size: 22px 22px;
  mask-image: linear-gradient(to bottom right, black 25%, transparent 85%);
}

.hero-intro,
.hero-card {
  position: relative;
  z-index: 1;
}

.hero-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  margin-bottom: 16px;
  border-radius: 999px;
  background: rgb(255 255 255 / 12%);
  border: 1px solid rgb(255 255 255 / 18%);
  color: #e0f2fe;
  font-size: 0.78rem;
  font-weight: 600;
  backdrop-filter: blur(8px);
}

.hero-intro h1 {
  margin: 0;
  font-size: clamp(2rem, 5.2vw, 3.75rem);
  line-height: 1.12;
  letter-spacing: -0.05em;
  font-weight: 800;
}

.hero-intro p {
  max-width: 29rem;
  margin: 18px 0 0;
  color: #e0f2fe;
  line-height: 1.75;
  font-size: 1rem;
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 16px;
  margin-top: 26px;
}

.hero-primary {
  --btn-primary-bg: #ffffff;
  --btn-primary-hover: #f0f9ff;
  --btn-primary-border: transparent;
  --on-accent: #0369a1;
  --accent-glow: rgb(255 255 255 / 22%);
  min-height: 44px;
  padding: 10px 20px;
  border-radius: 12px;
  font-weight: 700;
}

.hero-cta-arrow {
  transition: transform var(--dur-fast) var(--ease-spring);
}

.hero-primary:hover .hero-cta-arrow {
  transform: translate(2px, -2px);
}

.hero-link {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 44px;
  padding: 8px 16px;
  border-radius: 12px;
  border: 1px solid rgb(255 255 255 / 22%);
  background: rgb(255 255 255 / 8%);
  color: #f0f9ff;
  font-size: 0.875rem;
  font-weight: 650;
  text-decoration: none;
  backdrop-filter: blur(6px);
  transition: background-color var(--dur-fast) ease, border-color var(--dur-fast) ease, transform var(--dur-fast) var(--ease-spring);
}

.hero-link:hover {
  background: rgb(255 255 255 / 15%);
  border-color: rgb(255 255 255 / 38%);
  transform: translateY(-1px);
}

.starter {
  min-width: 0;
  border-radius: var(--radius);
  border: 1px solid rgb(255 255 255 / 14%);
  background: var(--surface);
  color: var(--ink);
  box-shadow: var(--shadow-lg);
  overflow: hidden;
}

.starter-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--line);
  background: var(--subtle);
}

.starter-title-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
}

.starter-icon {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border-radius: 8px;
  background: var(--easy-bg);
  color: var(--easy);
}

.starter-head h2 {
  margin: 0;
  font-size: 0.98rem;
  font-weight: 750;
}

.starter-badge {
  padding: 3px 9px;
  border-radius: 999px;
  background: var(--easy-bg);
  border: 1px solid var(--easy-border);
  color: var(--easy);
  font-size: 0.75rem;
  font-weight: 700;
}

.problem-id,
.contest-list time {
  color: var(--muted);
  font-size: 0.8125rem;
  font-variant-numeric: tabular-nums;
}

.problem-id {
  font-family: var(--mono);
  flex-shrink: 0;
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
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 18px;
  color: var(--ink);
  text-decoration: none;
  transition: background-color var(--dur-fast) ease;
}

.starter-list a:hover,
.contest-list a:hover {
  background: var(--accent-soft);
}

.starter-list a:focus-visible,
.contest-list a:focus-visible {
  outline-offset: -3px;
}

.problem-info {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
}

.starter-list a strong,
.contest-list a strong {
  overflow-wrap: anywhere;
  font-weight: 650;
}

.starter-diff {
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 0.7rem;
  font-weight: 700;
  background: var(--easy-bg);
  color: var(--easy);
}

.starter-go,
.contest-go {
  margin-left: auto;
  color: var(--muted);
  display: inline-flex;
  transition: transform var(--dur-fast) var(--ease-spring), color var(--dur-fast) ease;
}

.starter-list a:hover .starter-go,
.contest-list a:hover .contest-go {
  color: var(--accent-strong);
  transform: translate(2px, -2px);
}

.contests-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.contests-title-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
}

.section-icon {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 10px;
  background: var(--accent-soft);
  color: var(--accent-strong);
}

.contests-head h2 {
  margin: 0;
  font-size: 1.35rem;
  font-weight: 800;
  letter-spacing: -0.03em;
}

.all-contests-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.875rem;
  font-weight: 650;
  text-decoration: none;
  padding: 6px 10px;
  border-radius: 8px;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.all-contests-link:hover {
  background: var(--accent-soft);
}

.contest-content {
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
}

.contest-phase {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--medium-bg);
  border: 1px solid var(--medium-border);
  color: var(--medium);
  font-size: 0.75rem;
  font-weight: 700;
}

.contest-phase.live {
  background: var(--easy-bg);
  border-color: var(--easy-border);
  color: var(--easy);
}

.live-dot {
  position: relative;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--easy);
}

.live-dot::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: var(--easy);
  animation: oj-pulse-ring 1.8s cubic-bezier(0.24, 0, 0.38, 1) infinite;
}

.contest-list time {
  margin-left: auto;
}

.contest-go {
  margin-left: 4px;
}

.starter-state,
.contest-state {
  margin: 0;
  padding: 18px 20px;
  color: var(--muted);
  font-size: 0.875rem;
}

.text-button {
  border: 0;
  padding: 0 6px;
  background: transparent;
  color: var(--accent);
  font-weight: 650;
  cursor: pointer;
  text-decoration: underline;
}

@media (min-width: 780px) {
  .home-hero {
    grid-template-columns: minmax(0, 1.12fr) minmax(0, 0.88fr);
    min-height: 300px;
  }
}

@media (max-width: 520px) {
  .contest-list a {
    display: grid;
    grid-template-columns: auto 1fr auto;
    gap: 6px 10px;
  }

  .contest-list time {
    grid-column: 1 / 3;
    margin: 0;
  }

  .contest-go {
    grid-column: 3;
    grid-row: 1;
  }
}
</style>
