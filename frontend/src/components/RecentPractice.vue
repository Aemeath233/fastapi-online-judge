<script setup lang="ts">
import { onBeforeUnmount, ref, shallowRef, watch } from 'vue'

import { LANGUAGE_LABELS, listProblems } from '@/api/problems'
import { recentPracticeDrafts, type RecentDraft } from '@/composables/drafts'
import { useAuthStore } from '@/stores/auth'

interface Row extends RecentDraft {
  title: string
}

const auth = useAuthStore()
const rows = shallowRef<Row[]>([])
const loading = ref(false)
const failed = ref(false)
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
      slugs: recent.map((item) => item.slug), page_size: recent.length,
    }, { notifyUnauthorized: false })
    if (!current()) return
    const titleBySlug = new Map(result.items.map((item) => [item.slug, item.title]))
    rows.value = recent.flatMap((draft) => {
      const title = titleBySlug.get(draft.slug)
      return title ? [{ ...draft, title }] : []
    }).slice(0, 5)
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
  <section class="recent" aria-labelledby="recent-practice-title">
    <h2 id="recent-practice-title">继续做题</h2>
    <p v-if="loading" role="status">正在读取草稿对应的题目…</p>
    <p v-else-if="failed" role="alert">
      暂时无法读取题目。
      <button type="button" class="oj-button" @click="load">重试</button>
    </p>
    <p v-else-if="!rows.length">在题目页编辑代码后，本机草稿会出现在这里。</p>
    <ul v-else>
      <li v-for="row in rows" :key="row.slug">
        <router-link :to="{ path: `/problems/${row.slug}`, query: { lang: row.language } }">
          {{ row.title }}
        </router-link>
        <span>
          {{ LANGUAGE_LABELS[row.language] ?? row.language }}
          <template v-if="row.editedAt"> · {{ new Date(row.editedAt).toLocaleDateString('zh-CN') }}</template>
        </span>
      </li>
    </ul>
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
</style>
