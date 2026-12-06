<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { getFeaturedList, listFeaturedLists, type FeaturedListDetail, type FeaturedListSummary } from '@/api/featuredLists'
import { ApiError } from '@/api/http'
import { useLatestRead } from '@/composables/latestRead'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const reads = useLatestRead()
const statusLabels = { solved: '已通过', attempted: '已尝试', unattempted: '未开始' }
const id = computed(() => String(route.params.listId ?? ''))
const page = computed(() => {
  const value = Number(route.query.page)
  return Number.isInteger(value) && value >= 1 && value <= 1_000_000 ? value : 1
})
const items = ref<FeaturedListSummary[]>([])
const detail = ref<FeaturedListDetail | null>(null)
const loading = ref(false)
const error = ref('')

async function load() {
  const target = id.value
  const targetPage = page.value
  const generation = auth.sessionGeneration
  const read = reads.begin(() =>
    target === id.value && targetPage === page.value && generation === auth.sessionGeneration,
  )
  loading.value = true
  error.value = ''
  detail.value = null
  items.value = []
  try {
    if (target) {
      const result = await getFeaturedList(target, targetPage, read.options)
      if (read.current()) detail.value = result
    } else {
      const result = await listFeaturedLists(read.options)
      if (read.current()) items.value = result.items
    }
  } catch (cause) {
    if (read.current()) error.value = cause instanceof ApiError ? cause.message : '读取精选题单失败'
  } finally {
    if (read.current()) loading.value = false
  }
}

function changePage(value: number) {
  if (value < 1) return
  void router.push({ name: 'featured-lists', params: { listId: id.value }, query: value > 1 ? { page: value } : {} })
}

watch([id, page, () => auth.sessionGeneration], load, { immediate: true })
</script>

<template>
  <section class="featured">
    <header class="featured-head">
      <div>
        <router-link v-if="id" :to="{ name: 'featured-lists' }" class="back-link">全部精选题单</router-link>
        <h1 class="page-title">{{ detail?.list.name ?? '精选题单' }}</h1>
      </div>
      <router-link v-if="detail?.next_problem" class="oj-button oj-button--primary"
        :to="{ name: 'problem-detail', params: { slug: detail.next_problem.slug } }">继续做题</router-link>
    </header>
    <div v-if="error" class="panel" role="alert">{{ error }} <button class="oj-button" @click="load">重试</button></div>
    <p v-else-if="loading" role="status">正在加载…</p>
    <template v-else-if="detail">
      <div class="panel">
        <p v-if="detail.solved !== null" class="progress">
          已通过 {{ detail.solved }} / {{ detail.total }} 题
          <progress :value="detail.solved" :max="detail.total || 1" aria-label="题单进度" />
        </p>
        <ul v-if="detail.items.length" class="entries">
          <li v-for="problem in detail.items" :key="problem.id">
            <router-link :to="{ name: 'problem-detail', params: { slug: problem.slug } }">{{ problem.title }}</router-link>
            <span v-if="problem.practice_status">{{ statusLabels[problem.practice_status] }}</span>
          </li>
        </ul>
        <p v-else>{{ detail.total ? '这一页没有题目。' : '题单暂时没有公开题目。' }}</p>
      </div>
      <nav v-if="page > 1 || detail.total > detail.page_size" class="pagination" aria-label="题单分页">
        <button class="oj-button" :disabled="page === 1" @click="changePage(page - 1)">上一页</button>
        <span>第 {{ page }} 页</span>
        <button class="oj-button" :disabled="page * detail.page_size >= detail.total" @click="changePage(page + 1)">下一页</button>
      </nav>
    </template>
    <ul v-else-if="items.length" class="catalog">
      <li v-for="list in items" :key="list.id">
        <router-link :to="{ name: 'featured-lists', params: { listId: list.id } }">
          <strong>{{ list.name }}</strong><span>{{ list.total }} 题</span>
        </router-link>
      </li>
    </ul>
    <p v-else>暂无精选题单。</p>
  </section>
</template>

<style scoped>
.featured { max-width: 880px; margin: 0 auto; }
.featured-head, .entries li, .pagination { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.featured-head { margin-bottom: 24px; flex-wrap: wrap; }
.back-link { display: inline-block; margin-bottom: 8px; }
.catalog, .entries { list-style: none; padding: 0; margin: 0; }
.catalog { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(230px, 100%), 1fr)); gap: 12px; }
.catalog a, .panel { display: block; background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 18px; }
.catalog a { color: inherit; text-decoration: none; }
.catalog a:hover, .catalog a:focus-visible { border-color: var(--accent); }
.catalog strong, .catalog span { display: block; overflow-wrap: anywhere; }
.catalog span, .entries span { color: var(--muted); font-size: .875rem; }
.catalog span { margin-top: 6px; }
.entries li { padding: 10px 0; }
.entries li + li { border-top: 1px solid var(--line); }
.entries a { overflow-wrap: anywhere; }
.entries span { flex-shrink: 0; }
.progress { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; margin: 0 0 6px; }
.pagination { justify-content: flex-end; margin-top: 16px; }
</style>
