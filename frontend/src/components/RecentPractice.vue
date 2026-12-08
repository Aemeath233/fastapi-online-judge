<script setup lang="ts">
import { onBeforeUnmount, ref, shallowRef, watch } from 'vue'

import { LANGUAGE_LABELS, listProblems, type PracticeStatus } from '@/api/problems'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import OjIcon from '@/components/OjIcon.vue'
import { recentPracticeDrafts, type RecentDraft } from '@/composables/drafts'
import { useAuthStore } from '@/stores/auth'

interface Row extends RecentDraft {
  title: string
  slug: string
  status: PracticeStatus | null
}

const props = withDefaults(defineProps<{ compact?: boolean }>(), { compact: false })
const auth = useAuthStore()
const rows = shallowRef<Row[]>([])
const loading = ref(false)
const failed = ref(false)
const dateFormat = new Intl.DateTimeFormat('zh-CN', { month: 'numeric', day: 'numeric' })
let sequence = 0

async function load() {
  const id = auth.user?.id
  const session = auth.sessionGeneration
  const ticket = ++sequence
  const current = () => ticket === sequence && id === auth.user?.id &&
    session === auth.sessionGeneration
  rows.value = []
  failed.value = false
  loading.value = false
  const recent = id ? recentPracticeDrafts(id) : []
  if (!recent.length) return
  loading.value = true
  try {
    const result = await listProblems({
      ids: recent.map((item) => item.problemId), page_size: recent.length,
    }, { notifyUnauthorized: false })
    if (!current()) return
    const problems = new Map(result.items.map((item) => [String(item.id), item]))
    const mapped = recent.flatMap((draft) => {
      const problem = problems.get(draft.problemId)
      if (!problem) return []
      return [{
        ...draft,
        title: problem.title,
        slug: problem.slug,
        status: problem.my_practice_status,
      }]
    })
    const unsolved = mapped.filter((item) => item.status !== 'solved')
    const solved = mapped.filter((item) => item.status === 'solved')
    rows.value = [...unsolved, ...solved].slice(0, props.compact ? 3 : 5)
  } catch {
    if (current()) failed.value = true
  } finally {
    if (current()) loading.value = false
  }
}

watch([() => auth.user?.id, () => auth.sessionGeneration], load, { immediate: true })
onBeforeUnmount(() => { sequence += 1 })
</script>

<template>
  <section class="recent" :class="{ 'is-compact': compact }" aria-labelledby="recent-practice-title">
    <header class="recent-head">
      <h2 id="recent-practice-title">继续练习</h2>
      <span v-if="rows.length" class="recent-count">{{ rows.length }}</span>
    </header>
    <LoadingSkeleton v-if="loading" label="正在读取草稿对应的题目…" :rows="2" />
    <div v-else-if="failed" class="recent-state" role="alert">
      <span>暂时无法读取题目。</span>
      <button type="button" class="oj-button" @click="load">重试</button>
    </div>
    <div v-else-if="!rows.length" class="recent-state">
      <span>在题目页编辑代码后，本机草稿会保留在这里以便随时继续。</span>
      <router-link v-if="compact" to="/problems" class="state-link">前往题库</router-link>
    </div>
    <ul v-else class="recent-list">
      <li v-for="row in rows" :key="row.problemId">
        <router-link :to="{ path: `/problems/${row.slug}`, query: { lang: row.language } }">
          <div class="row-main">
            <span class="row-title">{{ row.title }}</span>
            <span class="row-meta">
              <span>{{ LANGUAGE_LABELS[row.language] ?? row.language }}</span>
              <span aria-hidden="true">·</span>
              <span>{{ row.status === 'solved' ? '已通过' : '近期练习' }}</span>
              <template v-if="row.editedAt">
                <span aria-hidden="true">·</span>
                <span class="date-text">{{ dateFormat.format(new Date(row.editedAt)) }}</span>
              </template>
            </span>
          </div>
          <span class="row-action" :class="{ 'is-continue': row.status !== 'solved' }">
            <span>{{ row.status === 'solved' ? '查看' : '继续' }}</span>
            <OjIcon name="arrow-up-right" :size="13" class="row-arrow" />
          </span>
        </router-link>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.recent {
  display: flex;
  flex-direction: column;
  margin-top: 18px;
  padding: 18px 20px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-card);
}

.recent.is-compact {
  margin-top: 0;
}

.recent-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.recent h2 {
  margin: 0;
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--ink);
}

.recent-count {
  color: var(--muted);
  font: 500 0.78rem/1.2 var(--mono);
  font-variant-numeric: tabular-nums;
}

.recent-state {
  margin: 0;
  padding: 6px 0 2px;
  color: var(--muted);
  font-size: 0.85rem;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.state-link {
  color: var(--accent);
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
}

.state-link:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}

.recent-list {
  padding: 0;
  margin: 0;
  list-style: none;
}

.recent-list li + li {
  border-top: 1px solid var(--line);
}

.recent-list a {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px 16px;
  padding: 10px;
  margin-inline: -10px;
  border-radius: var(--radius-sm);
  color: var(--ink);
  text-decoration: none;
  transition: background-color var(--dur-fast) ease;
}

.recent-list a:hover {
  background: var(--subtle);
}

.recent-list a:focus-visible {
  outline-offset: -2px;
}

.row-main {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.row-title {
  font-size: 0.9rem;
  font-weight: 400;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.recent-list a:hover .row-title {
  color: var(--accent);
}

.row-meta {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  color: var(--muted);
  font-size: 0.78rem;
}

.date-text {
  font-variant-numeric: tabular-nums;
}

.row-action {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  flex-shrink: 0;
  font-size: 0.8125rem;
  font-weight: 500;
  color: var(--muted);
  transition: color var(--dur-fast) ease;
}

.row-action.is-continue {
  color: var(--accent);
}

.recent-list a:hover .row-action {
  color: var(--accent-strong);
}

.row-arrow {
  opacity: 0.85;
}
</style>
