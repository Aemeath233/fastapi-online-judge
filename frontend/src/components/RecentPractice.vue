<script setup lang="ts">
import { onBeforeUnmount, ref, shallowRef, watch } from 'vue'

import { LANGUAGE_LABELS, listProblems } from '@/api/problems'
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
    <h2 id="recent-practice-title">继续做题</h2>
    <p v-if="loading" role="status">正在读取草稿对应的题目…</p>
    <p v-else-if="failed" role="alert">
      暂时无法读取题目。
      <button type="button" class="oj-button" @click="load">重试</button>
    </p>
    <p v-else-if="!rows.length">在题目页编辑代码后，本机草稿会出现在这里。</p>
    <ul v-else>
      <li v-for="row in rows" :key="row.problemId">
        <router-link :to="{ path: `/problems/${row.slug}`, query: { lang: row.language } }">
          {{ row.title }}
        </router-link>
        <span>
          {{ LANGUAGE_LABELS[row.language] ?? row.language }}
          <template v-if="row.editedAt"> · {{ new Date(row.editedAt).toLocaleDateString('zh-CN') }}</template>
        </span>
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
  padding: clamp(12px, 2vw, 22px);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}
.recent.is-compact { margin: 0; color: var(--ink); box-shadow: var(--shadow-sm); }
.recent h2 { margin: 0; font-size: 17px; }
.recent p, .recent li span { color: var(--muted); font-size: .8125rem; }
.recent ul { padding: 0; margin: 10px 0 0; list-style: none; }
.recent li {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 12px;
  padding: 9px 0;
  border-top: 1px solid var(--line);
}
.recent li a { color: var(--ink); overflow-wrap: anywhere; text-underline-offset: 3px; }
.recent li a:hover { color: var(--accent); }
.legacy-drafts { margin-top: 12px; }
.legacy-drafts details { margin: 8px 0 0 12px; }
.legacy-drafts pre { max-height: 16rem; overflow: auto; white-space: pre-wrap; }
</style>
