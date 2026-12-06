<script setup lang="ts">
import { onBeforeUnmount, ref, shallowRef, watch } from 'vue'

import { LANGUAGE_LABELS, listProblems } from '@/api/problems'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import OjIcon from '@/components/OjIcon.vue'
import { legacyPracticeDrafts, recentPracticeDrafts, type RecentDraft } from '@/composables/drafts'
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
const legacy = shallowRef<ReturnType<typeof legacyPracticeDrafts>>([])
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
  legacy.value = id && !props.compact ? legacyPracticeDrafts(id) : []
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
      <div class="recent-title-wrap">
        <span class="recent-icon" aria-hidden="true">
          <OjIcon name="code" :size="15" />
        </span>
        <h2 id="recent-practice-title">继续做题</h2>
      </div>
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
            <span v-if="row.editedAt" class="date-text">{{ new Date(row.editedAt).toLocaleDateString('zh-CN') }}</span>
            <OjIcon name="arrow-up-right" :size="14" class="row-arrow" />
          </span>
        </router-link>
      </li>
    </ul>
    <details v-if="legacy.length" class="legacy-drafts">
      <summary>旧版草稿（{{ legacy.length }}）</summary>
      <details v-for="item in legacy" :key="`${item.slug}:${item.language}`">
        <summary>{{ item.slug }} · {{ LANGUAGE_LABELS[item.language] ?? item.language }}</summary>
        <pre>{{ item.source }}</pre>
      </details>
    </details>
  </section>
</template>

<style scoped>
.recent {
  margin-top: 18px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
}

.recent.is-compact {
  margin: 0;
  color: var(--ink);
  border-color: rgb(255 255 255 / 14%);
  box-shadow: var(--shadow-lg);
}

.recent-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--line);
  background: var(--subtle);
}

.recent-title-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
}

.recent-icon {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border-radius: 8px;
  background: var(--accent-soft);
  color: var(--accent-strong);
}

.recent h2 {
  margin: 0;
  font-size: 0.98rem;
  font-weight: 750;
}

.recent-count {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--surface);
  border: 1px solid var(--line);
  color: var(--muted);
  font: 600 0.75rem/1.3 var(--mono);
}

.recent-state {
  margin: 0;
  padding: 18px;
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
  padding: 13px 18px;
  color: var(--ink);
  text-decoration: none;
  transition: background-color var(--dur-fast) ease;
}

.recent-list a:hover {
  background: var(--accent-soft);
}

.row-title {
  font-weight: 650;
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
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--subtle);
  border: 1px solid var(--line);
  color: var(--ink);
  font-weight: 600;
}

.date-text {
  font-variant-numeric: tabular-nums;
}

.row-arrow {
  color: var(--muted);
  transition: transform var(--dur-fast) var(--ease-spring), color var(--dur-fast) ease;
}

.recent-list a:hover .row-arrow {
  color: var(--accent-strong);
  transform: translate(2px, -2px);
}

.legacy-drafts {
  padding: 12px 18px;
  border-top: 1px solid var(--line);
}

.legacy-drafts summary {
  cursor: pointer;
  color: var(--muted);
  font-size: 0.85rem;
}

.legacy-drafts details {
  margin: 8px 0 0 12px;
}

.legacy-drafts pre {
  max-height: 16rem;
  overflow: auto;
  white-space: pre-wrap;
  padding: 10px;
  border-radius: 8px;
  background: var(--subtle);
  font-family: var(--mono);
  font-size: 0.8125rem;
}
</style>
