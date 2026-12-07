<script setup lang="ts">
import { onBeforeUnmount, ref, shallowRef, watch } from 'vue'

import { LANGUAGE_LABELS, listProblems } from '@/api/problems'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import OjIcon from '@/components/OjIcon.vue'
import { recentPracticeDrafts, type RecentDraft } from '@/composables/drafts'
import { useAuthStore } from '@/stores/auth'

interface Row extends RecentDraft {
  title: string
  slug: string
}

const props = withDefaults(defineProps<{ compact?: boolean }>(), { compact: false })
const auth = useAuthStore()
const rows = shallowRef<Row[]>([])
const loading = ref(false)
const failed = ref(false)
const dateFormat = new Intl.DateTimeFormat('zh-CN')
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
    rows.value = recent.flatMap((draft) => {
      const problem = problems.get(draft.problemId)
      return problem && (!props.compact || problem.my_practice_status !== 'solved')
        ? [{ ...draft, title: problem.title, slug: problem.slug }] : []
    }).slice(0, props.compact ? 2 : 5)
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
      <h2 id="recent-practice-title">继续做题</h2>
      <span v-if="rows.length" class="recent-count">{{ rows.length }}</span>
    </header>
    <LoadingSkeleton v-if="loading" label="正在读取草稿对应的题目…" :rows="2" />
    <p v-else-if="failed" class="recent-state" role="alert">
      暂时无法读取题目。
      <button type="button" class="oj-button" @click="load">重试</button>
    </p>
    <p v-else-if="!rows.length" class="recent-state">在题目页编辑代码后，本机草稿会出现在这里。</p>
    <ul v-else class="recent-list">
      <li v-for="row in rows" :key="row.problemId">
        <router-link :to="{ path: `/problems/${row.slug}`, query: { lang: row.language } }">
          <strong class="row-title">{{ row.title }}</strong>
          <span class="row-meta">
            <span class="lang-pill">{{ LANGUAGE_LABELS[row.language] ?? row.language }}</span>
            <span v-if="row.editedAt" class="date-text">{{ dateFormat.format(new Date(row.editedAt)) }}</span>
            <OjIcon name="arrow-up-right" :size="14" class="row-arrow" />
          </span>
        </router-link>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.recent {
  margin-top: 18px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: none;
  overflow: hidden;
}

.recent.is-compact {
  margin-top: 0;
}

.recent-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--line);
}

.recent h2 {
  margin: 0;
  font-size: 0.95rem;
  font-weight: 650;
}

.recent-count {
  color: var(--muted);
  font: 550 0.78rem/1.2 var(--mono);
  font-variant-numeric: tabular-nums;
}

.recent-state {
  margin: 0;
  padding: 16px;
  color: var(--muted);
  font-size: 0.85rem;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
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
  flex-wrap: wrap;
  gap: 8px 12px;
  padding: 11px 16px;
  color: var(--ink);
  text-decoration: none;
  transition: background-color var(--dur-fast) ease;
}

.recent-list a:hover {
  background: var(--subtle);
}

.recent-list a:focus-visible {
  outline-offset: -3px;
}

.row-title {
  font-weight: 550;
  overflow-wrap: anywhere;
}

.recent-list a:hover .row-title {
  color: var(--accent-strong);
}

.row-meta {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 0.78rem;
}

.lang-pill {
  padding: 2px 7px;
  border-radius: var(--radius-sm);
  background: var(--subtle);
  border: 1px solid var(--line);
  color: var(--ink-secondary);
  font-weight: 550;
}

.date-text {
  font-variant-numeric: tabular-nums;
}

.row-arrow {
  color: var(--muted);
  transition: color var(--dur-fast) ease;
}

.recent-list a:hover .row-arrow {
  color: var(--accent-strong);
}
</style>
