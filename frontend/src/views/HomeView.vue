<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { listContests, type ContestListItem } from '@/api/contests'
import { listFeaturedLists, type FeaturedListSummary } from '@/api/featuredLists'
import { DIFFICULTY_LABELS, listProblems, type ProblemListItem } from '@/api/problems'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import OjIcon from '@/components/OjIcon.vue'
import PracticeProgress from '@/components/PracticeProgress.vue'
import RecentPractice from '@/components/RecentPractice.vue'
import SubmissionActivity from '@/components/SubmissionActivity.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const starterProblems = ref<ProblemListItem[]>([])
const featuredLists = ref<FeaturedListSummary[]>([])
const contests = ref<ContestListItem[]>([])
const readingProblems = ref(true)
const readingFeatured = ref(true)
const readingContests = ref(true)
const problemsFailed = ref(false)
const featuredFailed = ref(false)
const contestsFailed = ref(false)
const contestStart = new Intl.DateTimeFormat('zh-CN', {
  month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit',
})

async function loadStarterProblems(): Promise<void> {
  readingProblems.value = true
  problemsFailed.value = false
  try {
    const page = await listProblems({ difficulty: 'easy', page_size: 5 }, { notifyUnauthorized: false })
    starterProblems.value = page.items
  } catch {
    problemsFailed.value = true
  } finally {
    readingProblems.value = false
  }
}

async function loadFeaturedLists(): Promise<void> {
  readingFeatured.value = true
  featuredFailed.value = false
  try {
    const data = await listFeaturedLists({ notifyUnauthorized: false })
    featuredLists.value = data.items.slice(0, 4)
  } catch {
    featuredFailed.value = true
  } finally {
    readingFeatured.value = false
  }
}

async function loadContests(): Promise<void> {
  readingContests.value = true
  contestsFailed.value = false
  const pages = await Promise.allSettled([
    listContests({ phase: 'running', page_size: 4 }),
    listContests({ phase: 'upcoming', page_size: 4 }),
  ])
  contests.value = pages.flatMap((result) =>
    result.status === 'fulfilled' ? result.value.items : [],
  ).slice(0, 4)
  contestsFailed.value = pages.some((result) => result.status === 'rejected')
  readingContests.value = false
}

onMounted(() => {
  void loadStarterProblems()
  void loadFeaturedLists()
  void loadContests()
})
</script>

<template>
  <div class="home">
    <header class="workbench-head oj-stagger" style="--stagger: 0">
      <div class="workbench-title">
        <h1 class="page-title">{{ auth.isAuthenticated ? '练习工作台' : 'FastAPI OJ' }}</h1>
        <p class="workbench-desc">
          {{ auth.isAuthenticated ? '你的编程练习与学习进度' : '在线编写代码并实时提交评测，支持 C++17、Python 3 与 Java 21。' }}
        </p>
      </div>
      <div class="workbench-actions">
        <router-link to="/problems" class="oj-button oj-button--primary">
          <span>进入题库</span>
          <OjIcon name="arrow-up-right" :size="15" />
        </router-link>
        <router-link to="/contests" class="oj-button">
          <span>浏览比赛</span>
        </router-link>
      </div>
    </header>

    <template v-if="auth.isAuthenticated">
      <div class="workbench-top oj-stagger" style="--stagger: 1">
        <RecentPractice compact />
        <PracticeProgress />
      </div>

      <SubmissionActivity class="oj-stagger" style="--stagger: 2" />

      <div class="workbench-bottom oj-stagger" style="--stagger: 3">
        <section class="panel" aria-labelledby="featured-lists-home" :aria-busy="readingFeatured">
          <header class="panel-head">
            <h2 id="featured-lists-home">精选题单</h2>
            <router-link :to="{ name: 'featured-lists' }" class="panel-link">
              <span>全部题单</span>
              <OjIcon name="arrow-up-right" :size="14" />
            </router-link>
          </header>
          <LoadingSkeleton v-if="readingFeatured" label="正在加载精选题单" :rows="2" />
          <div v-else-if="featuredFailed" class="panel-state" role="status">
            <span>精选题单暂不可用。</span>
            <button type="button" class="text-button" @click="loadFeaturedLists">重试</button>
          </div>
          <ul v-else-if="featuredLists.length" class="row-list">
            <li v-for="list in featuredLists" :key="list.id">
              <router-link
                :to="{ name: 'featured-lists', params: { listId: list.id } }"
                class="featured-row"
              >
                <strong class="row-title">{{ list.name }}</strong>
                <span class="row-count">{{ list.total }} 题</span>
                <span class="row-go" aria-hidden="true">
                  <OjIcon name="arrow-up-right" :size="14" />
                </span>
              </router-link>
            </li>
          </ul>
          <p v-else class="panel-state">暂无精选题单，可以从题库自由选题练习。</p>
        </section>

        <section class="panel" aria-labelledby="recent-contests" :aria-busy="readingContests">
          <header class="panel-head">
            <h2 id="recent-contests">近期比赛</h2>
            <router-link to="/contests" class="panel-link">
              <span>全部比赛</span>
              <OjIcon name="arrow-up-right" :size="14" />
            </router-link>
          </header>
          <LoadingSkeleton v-if="readingContests" label="正在加载比赛" :rows="2" />
          <template v-else>
            <ul v-if="contests.length" class="row-list">
              <li v-for="contest in contests" :key="contest.id">
                <router-link :to="{ name: 'contest-detail', params: { id: contest.id } }" class="contest-row">
                  <span class="contest-phase" :class="{ live: contest.phase === 'running' }">
                    <span v-if="contest.phase === 'running'" class="live-dot" aria-hidden="true" />
                    <span>{{ contest.phase === 'running' ? '进行中' : '即将开始' }}</span>
                  </span>
                  <strong class="row-title">{{ contest.title }}</strong>
                  <time :datetime="contest.start_at">
                    {{ contestStart.format(new Date(contest.start_at)) }}
                  </time>
                  <span class="row-go" aria-hidden="true">
                    <OjIcon name="arrow-up-right" :size="14" />
                  </span>
                </router-link>
              </li>
            </ul>
            <div v-if="contestsFailed" class="panel-state" role="status">
              <span>部分比赛信息暂不可用。</span>
              <button type="button" class="text-button" @click="loadContests">重试</button>
            </div>
            <p v-else-if="!contests.length" class="panel-state">暂无即将开始或正在进行的比赛。</p>
          </template>
        </section>
      </div>
    </template>

    <div v-else class="workbench-bottom oj-stagger" style="--stagger: 1">
      <section class="panel" aria-labelledby="starter-title" :aria-busy="readingProblems">
        <header class="panel-head">
          <h2 id="starter-title">入门练习</h2>
          <span class="panel-meta">简单</span>
        </header>
        <LoadingSkeleton v-if="readingProblems" label="正在加载题目" :rows="4" />
        <div v-else-if="problemsFailed" class="panel-state" role="status">
          <span>暂时无法读取题目。</span>
          <button type="button" class="text-button" @click="loadStarterProblems">重试</button>
        </div>
        <ul v-else-if="starterProblems.length" class="row-list">
          <li v-for="problem in starterProblems" :key="problem.id">
            <router-link :to="{ name: 'problem-detail', params: { slug: problem.slug } }" class="starter-row">
              <span class="problem-id">#{{ problem.id }}</span>
              <strong class="row-title">{{ problem.title }}</strong>
              <span class="starter-diff" :class="problem.difficulty">{{ DIFFICULTY_LABELS[problem.difficulty] }}</span>
              <span class="row-go" aria-hidden="true">
                <OjIcon name="arrow-up-right" :size="14" />
              </span>
            </router-link>
          </li>
        </ul>
        <p v-else class="panel-state">暂无入门题目，可以到题库浏览其他题目。</p>
      </section>

      <section class="panel" aria-labelledby="recent-contests-anon" :aria-busy="readingContests">
        <header class="panel-head">
          <h2 id="recent-contests-anon">近期比赛</h2>
          <router-link to="/contests" class="panel-link">
            <span>全部比赛</span>
            <OjIcon name="arrow-up-right" :size="14" />
          </router-link>
        </header>
        <LoadingSkeleton v-if="readingContests" label="正在加载比赛" :rows="4" />
        <template v-else>
          <ul v-if="contests.length" class="row-list">
            <li v-for="contest in contests" :key="contest.id">
              <router-link :to="{ name: 'contest-detail', params: { id: contest.id } }" class="contest-row">
                <span class="contest-phase" :class="{ live: contest.phase === 'running' }">
                  <span v-if="contest.phase === 'running'" class="live-dot" aria-hidden="true" />
                  <span>{{ contest.phase === 'running' ? '进行中' : '即将开始' }}</span>
                </span>
                <strong class="row-title">{{ contest.title }}</strong>
                <time :datetime="contest.start_at">
                  {{ contestStart.format(new Date(contest.start_at)) }}
                </time>
                <span class="row-go" aria-hidden="true">
                  <OjIcon name="arrow-up-right" :size="14" />
                </span>
              </router-link>
            </li>
          </ul>
          <div v-if="contestsFailed" class="panel-state" role="status">
            <span>部分比赛信息暂不可用。</span>
            <button type="button" class="text-button" @click="loadContests">重试</button>
          </div>
          <p v-else-if="!contests.length" class="panel-state">暂无即将开始或正在进行的比赛。</p>
        </template>
      </section>
    </div>
  </div>
</template>

<style scoped>
.home {
  display: grid;
  gap: 20px;
}

.workbench-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px 24px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--line);
}

.workbench-desc {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 0.92rem;
}

.workbench-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.workbench-top,
.workbench-bottom {
  display: grid;
  gap: 18px;
  min-width: 0;
}

.workbench-top > *,
.workbench-bottom > * {
  min-width: 0;
}

@media (min-width: 900px) {
  .workbench-top {
    grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
    align-items: stretch;
  }
}

@media (min-width: 860px) {
  .workbench-bottom {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    align-items: start;
  }
}

.panel {
  min-width: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 13px 18px;
  border-bottom: 1px solid var(--line);
}

.panel-head h2 {
  margin: 0;
  font-size: 1rem;
  font-weight: 650;
  color: var(--ink);
}

.panel-meta {
  color: var(--muted);
  font-size: 0.8125rem;
  font-weight: 500;
}

.panel-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--muted);
  font-size: 0.85rem;
  font-weight: 550;
  text-decoration: none;
  transition: color var(--dur-fast) ease;
}

.panel-link:hover {
  color: var(--accent-strong);
}

.row-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.row-list li + li {
  border-top: 1px solid var(--line);
}

.starter-row,
.featured-row,
.contest-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 13px 18px;
  color: var(--ink);
  text-decoration: none;
  transition: background-color var(--dur-fast) ease;
}

.starter-row:hover,
.featured-row:hover,
.contest-row:hover {
  background: var(--subtle);
}

.starter-row:focus-visible,
.featured-row:focus-visible,
.contest-row:focus-visible {
  outline-offset: -3px;
}

.problem-id {
  color: var(--muted);
  font-family: var(--mono);
  font-size: 0.84rem;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}

.row-title {
  min-width: 0;
  font-size: 0.9375rem;
  font-weight: 550;
  overflow-wrap: anywhere;
}

.row-count {
  margin-left: auto;
  color: var(--muted);
  font-size: 0.825rem;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}

.starter-row:hover .row-title,
.featured-row:hover .row-title,
.contest-row:hover .row-title {
  color: var(--accent-strong);
}

.starter-diff {
  margin-left: auto;
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  font-size: 0.78rem;
  font-weight: 600;
  background: var(--easy-bg);
  color: var(--easy);
  flex-shrink: 0;
}

.contest-phase {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  background: var(--subtle);
  border: 1px solid var(--line);
  color: var(--muted);
  font-size: 0.78rem;
  font-weight: 600;
}

.contest-phase.live {
  background: var(--easy-bg);
  border-color: var(--easy-border);
  color: var(--easy);
}

.live-dot {
  position: relative;
  width: 6px;
  height: 6px;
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

.contest-row time {
  margin-left: auto;
  color: var(--muted);
  font-size: 0.84rem;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}

.row-go {
  color: var(--muted);
  display: inline-flex;
  flex-shrink: 0;
  transition: color var(--dur-fast) ease;
}

.starter-row:hover .row-go,
.featured-row:hover .row-go,
.contest-row:hover .row-go {
  color: var(--accent-strong);
}

.panel-state {
  margin: 0;
  padding: 20px 18px;
  color: var(--muted);
  font-size: 0.875rem;
}

.text-button {
  border: 0;
  padding: 0 6px;
  background: transparent;
  color: var(--accent);
  font-weight: 600;
  cursor: pointer;
  text-decoration: underline;
}

@media (max-width: 520px) {
  .contest-row {
    display: grid;
    grid-template-columns: auto 1fr auto;
    gap: 6px 10px;
  }

  .contest-row time {
    grid-column: 1 / 3;
    margin: 0;
  }

  .contest-row .row-go {
    grid-column: 3;
    grid-row: 1;
  }
}
</style>
