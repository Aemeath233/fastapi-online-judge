<script setup lang="ts">
import { computed, onBeforeUnmount, shallowRef, watch } from 'vue'

import { DIFFICULTY_LABELS, listProblems, type Difficulty } from '@/api/problems'
import AnimatedNumber from '@/components/AnimatedNumber.vue'
import OjIcon from '@/components/OjIcon.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const difficulties = ['easy', 'medium', 'hard'] as const
const counts = shallowRef<Partial<Record<Difficulty, number>>>({})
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

watch([() => auth.user?.id, () => auth.sessionGeneration], async ([userId]) => {
  pending?.abort()
  counts.value = {}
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
}, { immediate: true })
onBeforeUnmount(() => pending?.abort())
</script>

<template>
  <section class="practice-progress oj-card-interactive" aria-label="按难度统计已通过题目">
    <header class="progress-head">
      <div class="progress-title-wrap">
        <span class="progress-icon" aria-hidden="true">
          <OjIcon name="flame" :size="16" />
        </span>
        <h2>刷题进度</h2>
      </div>
      <div class="total-badge">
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

    <div class="difficulty-grid">
      <router-link
        v-for="difficulty in difficulties"
        :key="difficulty"
        :to="{ name: 'problems', query: { difficulty, progress: 'solved' } }"
        class="diff-card"
        :class="difficulty"
      >
        <span class="diff-label">{{ DIFFICULTY_LABELS[difficulty] }}</span>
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
  gap: 16px;
  padding: clamp(16px, 2.4vw, 22px);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
}

.progress-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.progress-title-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
}

.progress-icon {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: var(--accent-soft);
  color: var(--accent-strong);
}

.practice-progress h2 {
  margin: 0;
  font-size: 1rem;
  font-weight: 750;
}

.total-badge {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--subtle);
  border: 1px solid var(--line);
}

.total-label {
  color: var(--muted);
  font-size: 0.75rem;
}

.total-value {
  color: var(--accent-strong);
  font: 700 1.05rem/1 var(--mono);
}

.progress-bar {
  display: flex;
  gap: 3px;
  height: 8px;
  padding: 2px;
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
  padding: 11px 12px;
  border-radius: 10px;
  border: 1px solid var(--line);
  background: var(--subtle);
  text-decoration: none;
  transition:
    transform var(--dur-fast) var(--ease-spring),
    border-color var(--dur-fast) ease,
    box-shadow var(--dur-fast) ease;
}

.diff-card:hover {
  transform: translateY(-2px);
  box-shadow: var(--shadow-xs);
}

.diff-card.easy {
  background: var(--easy-bg);
  border-color: var(--easy-border);
}

.diff-card.medium {
  background: var(--medium-bg);
  border-color: var(--medium-border);
}

.diff-card.hard {
  background: var(--hard-bg);
  border-color: var(--hard-border);
}

.diff-label {
  font-size: 0.78rem;
  font-weight: 650;
  color: var(--muted);
}

.diff-card.easy .diff-label { color: var(--easy); }
.diff-card.medium .diff-label { color: var(--medium); }
.diff-card.hard .diff-label { color: var(--hard); }

.diff-value {
  color: var(--ink);
  font: 700 1.35rem/1.15 var(--mono);
}
</style>
