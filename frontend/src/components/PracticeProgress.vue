<script setup lang="ts">
import { onBeforeUnmount, shallowRef, watch } from 'vue'
import { DIFFICULTY_LABELS, listProblems, type Difficulty } from '@/api/problems'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const difficulties = ['easy', 'medium', 'hard'] as const
const counts = shallowRef<Partial<Record<Difficulty, number>>>({})
let pending: AbortController | undefined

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
  <section class="practice-progress" aria-label="按难度统计已通过题目">
    <h2>刷题进度</h2>
    <div>
      <router-link v-for="difficulty in difficulties" :key="difficulty"
        :to="{ name: 'problems', query: { difficulty, progress: 'solved' } }">
        <span>{{ DIFFICULTY_LABELS[difficulty] }}</span>
        <strong>{{ counts[difficulty] ?? '—' }}</strong>
      </router-link>
    </div>
  </section>
</template>

<style scoped>
.practice-progress { padding: 16px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); }
.practice-progress h2 { margin: 0 0 10px; font-size: 1rem; }
.practice-progress div { display: flex; flex-wrap: wrap; gap: 10px; }
.practice-progress a { min-width: 72px; padding: 8px 10px; background: var(--subtle); border-radius: 6px; text-decoration: none; }
.practice-progress span, .practice-progress strong { display: block; }
.practice-progress span { color: var(--muted); font-size: .8rem; }
.practice-progress strong { font: 600 1.25rem var(--mono); }
</style>
