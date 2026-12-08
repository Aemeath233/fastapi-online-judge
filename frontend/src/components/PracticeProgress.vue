<script setup lang="ts">
import { computed, onBeforeUnmount, shallowRef, watch } from 'vue'

import { DIFFICULTY_LABELS, listProblems, type Difficulty } from '@/api/problems'
import AnimatedNumber from '@/components/AnimatedNumber.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const difficulties = ['easy', 'medium', 'hard'] as const
const solvedCounts = shallowRef<Partial<Record<Difficulty, number>>>({})
const totalCounts = shallowRef<Partial<Record<Difficulty, number>>>({})
const loadFailed = shallowRef(false)
let pending: AbortController | undefined

const loadedSolved = computed(() =>
  difficulties.some((difficulty) => typeof solvedCounts.value[difficulty] === 'number'),
)

const loadedTotals = computed(() =>
  difficulties.some((difficulty) => typeof totalCounts.value[difficulty] === 'number'),
)

const totalSolved = computed(() => {
  if (!loadedSolved.value) return null
  return difficulties.reduce((sum, difficulty) => sum + (solvedCounts.value[difficulty] ?? 0), 0)
})

const totalProblems = computed(() => {
  if (!loadedTotals.value) return null
  return difficulties.reduce((sum, difficulty) => sum + (totalCounts.value[difficulty] ?? 0), 0)
})

const completionPercent = computed(() => {
  if (totalSolved.value === null || !totalProblems.value) return null
  return Math.round((totalSolved.value / totalProblems.value) * 100)
})

const activeSegments = computed(() =>
  difficulties.filter((difficulty) => (solvedCounts.value[difficulty] ?? 0) > 0),
)

function sharePercent(difficulty: Difficulty): string {
  const total = totalProblems.value
  const current = solvedCounts.value[difficulty]
  if (!total || !current) return '0%'
  const raw = (current / total) * 100
  return `${Math.max(2, Number(raw.toFixed(1)))}%`
}

async function loadProgress(): Promise<void> {
  pending?.abort()
  solvedCounts.value = {}
  totalCounts.value = {}
  loadFailed.value = false
  const userId = auth.user?.id
  if (!userId) return
  const controller = new AbortController()
  pending = controller
  const opts = { notifyUnauthorized: false, signal: controller.signal } as const

  const [solvedRes, totalRes] = await Promise.all([
    Promise.allSettled(
      difficulties.map((difficulty) => listProblems({ difficulty, practice_status: 'solved', page_size: 1 }, opts)),
    ),
    Promise.allSettled(
      difficulties.map((difficulty) => listProblems({ difficulty, page_size: 1 }, opts)),
    ),
  ])
  if (controller.signal.aborted) return

  solvedCounts.value = Object.fromEntries(
    solvedRes.flatMap((value, index) =>
      value.status === 'fulfilled' ? [[difficulties[index], value.value.total]] : [],
    ),
  )
  totalCounts.value = Object.fromEntries(
    totalRes.flatMap((value, index) =>
      value.status === 'fulfilled' ? [[difficulties[index], value.value.total]] : [],
    ),
  )
  loadFailed.value = solvedRes.every((value) => value.status === 'rejected')
}

watch([() => auth.user?.id, () => auth.sessionGeneration], () => {
  void loadProgress()
}, { immediate: true })
onBeforeUnmount(() => pending?.abort())
</script>

<template>
  <section class="practice-progress" aria-label="按难度统计已通过题目">
    <header class="progress-head">
      <h2>刷题进度</h2>
      <span v-if="totalProblems !== null" class="total-problems">
        <template v-if="completionPercent !== null">{{ completionPercent }}% · </template>共 {{ totalProblems }} 题
      </span>
    </header>

    <div class="progress-hero">
      <strong class="hero-value"><AnimatedNumber :value="totalSolved" /></strong>
      <span class="hero-label">道题已通过</span>
    </div>

    <div class="progress-bar" aria-hidden="true">
      <span
        v-for="difficulty in activeSegments"
        :key="difficulty"
        class="progress-segment"
        :class="difficulty"
        :style="{ width: sharePercent(difficulty) }"
      />
    </div>

    <div v-if="loadFailed" class="progress-error" role="status">
      <span>暂时无法读取刷题进度。</span>
      <button type="button" class="retry-btn" @click="loadProgress">重试</button>
    </div>

    <div class="difficulty-row">
      <router-link
        v-for="difficulty in difficulties"
        :key="difficulty"
        :to="{ name: 'problems', query: { difficulty, progress: 'solved' } }"
        class="diff-item"
        :class="difficulty"
      >
        <span class="diff-name">{{ DIFFICULTY_LABELS[difficulty] }}</span>
        <span class="diff-value">
          <AnimatedNumber :value="solvedCounts[difficulty]" /><span v-if="totalCounts[difficulty] !== undefined" class="diff-denom">/{{ totalCounts[difficulty] }}</span>
        </span>
      </router-link>
    </div>
  </section>
</template>

<style scoped>
.practice-progress {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
  padding: 18px 20px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-card);
}

.progress-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.practice-progress h2 {
  margin: 0;
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--ink);
}

.total-problems {
  color: var(--muted);
  font-size: 0.78rem;
  font-variant-numeric: tabular-nums;
}

.progress-hero {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.hero-value {
  color: var(--ink);
  font: 600 2.125rem/1 var(--mono);
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.04em;
}

.hero-label {
  color: var(--muted);
  font-size: 0.85rem;
  font-weight: 400;
}

.progress-bar {
  display: flex;
  gap: 2px;
  height: 6px;
  border-radius: 999px;
  background: var(--subtle-hover);
  overflow: hidden;
}

.progress-segment {
  height: 100%;
  transition: width var(--dur-slow) var(--ease-out);
}

.progress-segment:first-child {
  border-top-left-radius: 999px;
  border-bottom-left-radius: 999px;
}

.progress-segment:last-child {
  border-top-right-radius: 999px;
  border-bottom-right-radius: 999px;
}

.progress-segment.easy {
  background: var(--easy);
}

.progress-segment.medium {
  background: var(--medium);
}

.progress-segment.hard {
  background: var(--hard);
}

.difficulty-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 14px;
  padding-top: 2px;
}

.diff-item {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  padding: 4px 8px;
  margin-left: -8px;
  border-radius: var(--radius-sm);
  text-decoration: none;
  font-size: 0.8125rem;
  color: var(--ink-secondary);
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.diff-item:hover {
  background: var(--subtle);
  color: var(--ink);
}

.diff-name {
  font-weight: 500;
}

.diff-item.easy .diff-name { color: var(--easy); }
.diff-item.medium .diff-name { color: var(--medium); }
.diff-item.hard .diff-name { color: var(--hard); }

.diff-value {
  color: var(--ink);
  font: 500 0.8125rem/1 var(--mono);
  font-variant-numeric: tabular-nums;
}

.diff-denom {
  color: var(--muted);
  font-weight: 400;
}

.progress-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 0.8rem;
  color: var(--muted);
}

.retry-btn {
  border: 0;
  padding: 0;
  background: transparent;
  color: var(--accent);
  font-weight: 500;
  cursor: pointer;
  text-decoration: underline;
}
</style>
