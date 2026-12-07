<script setup lang="ts">
import { computed, onBeforeUnmount, shallowRef, watch } from 'vue'

import { DIFFICULTY_LABELS, listProblems, type Difficulty } from '@/api/problems'
import AnimatedNumber from '@/components/AnimatedNumber.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const difficulties = ['easy', 'medium', 'hard'] as const
const counts = shallowRef<Partial<Record<Difficulty, number>>>({})
const loadFailed = shallowRef(false)
let pending: AbortController | undefined

const loadedCount = computed(() =>
  difficulties.some((difficulty) => typeof counts.value[difficulty] === 'number'),
)

const totalSolved = computed(() => {
  if (!loadedCount.value) return null
  return difficulties.reduce((sum, difficulty) => sum + (counts.value[difficulty] ?? 0), 0)
})

function sharePercent(difficulty: Difficulty): string {
  const total = totalSolved.value
  const current = counts.value[difficulty]
  if (!total || !current) return '0%'
  return `${Math.max(4, Math.round((current / total) * 100))}%`
}

async function loadProgress(): Promise<void> {
  pending?.abort()
  counts.value = {}
  loadFailed.value = false
  const userId = auth.user?.id
  if (!userId) return
  const controller = new AbortController()
  pending = controller
  const values = await Promise.allSettled(difficulties.map((difficulty) => listProblems({
    difficulty, practice_status: 'solved', page_size: 1,
  }, { notifyUnauthorized: false, signal: controller.signal })))
  if (controller.signal.aborted) return
  counts.value = Object.fromEntries(values.flatMap((value, index) =>
    value.status === 'fulfilled' ? [[difficulties[index], value.value.total]] : [],
  ))
  loadFailed.value = values.every((value) => value.status === 'rejected')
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
      <div class="total-summary">
        <span class="total-label">累计通过</span>
        <strong class="total-value"><AnimatedNumber :value="totalSolved" /></strong>
      </div>
    </header>

    <div class="progress-bar" aria-hidden="true">
      <span
        v-for="difficulty in difficulties"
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

    <div class="difficulty-grid">
      <router-link
        v-for="difficulty in difficulties"
        :key="difficulty"
        :to="{ name: 'problems', query: { difficulty, progress: 'solved' } }"
        class="diff-card"
        :class="difficulty"
      >
        <span class="diff-label">
          <span class="diff-dot" aria-hidden="true" />
          <span>{{ DIFFICULTY_LABELS[difficulty] }}</span>
        </span>
        <strong class="diff-value"><AnimatedNumber :value="counts[difficulty]" /></strong>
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
  box-shadow: none;
}

.progress-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.practice-progress h2 {
  margin: 0;
  font-size: 0.95rem;
  font-weight: 650;
}

.total-summary {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
}

.total-label {
  color: var(--muted);
  font-size: 0.8rem;
}

.total-value {
  color: var(--ink);
  font: 600 1rem/1 var(--mono);
  font-variant-numeric: tabular-nums;
}

.progress-bar {
  display: flex;
  gap: 3px;
  height: 6px;
  padding: 1px;
  border-radius: 999px;
  background: var(--subtle);
  overflow: hidden;
}

.progress-segment {
  height: 100%;
  border-radius: 999px;
  transition: width var(--dur-slow) var(--ease-out);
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

.difficulty-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.diff-card {
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--line);
  background: var(--subtle);
  text-decoration: none;
  transition: border-color var(--dur-fast) ease, background-color var(--dur-fast) ease;
}

.diff-card:hover {
  border-color: var(--line-strong);
  background: var(--surface);
}

.diff-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--ink-secondary);
}

.diff-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
}

.diff-card.easy .diff-dot { background: var(--easy); }
.diff-card.medium .diff-dot { background: var(--medium); }
.diff-card.hard .diff-dot { background: var(--hard); }

.diff-value {
  color: var(--ink);
  font: 600 1.25rem/1.15 var(--mono);
  font-variant-numeric: tabular-nums;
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
  color: var(--accent-strong);
  font-weight: 600;
  cursor: pointer;
  text-decoration: underline;
}
</style>
