<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { getFeaturedList, listFeaturedLists, type FeaturedListDetail, type FeaturedListSummary } from '@/api/featuredLists'
import { ApiError } from '@/api/http'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import OjIcon, { type OjIconName } from '@/components/OjIcon.vue'
import { useLatestRead } from '@/composables/latestRead'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const reads = useLatestRead()
const statusLabels = { solved: '已通过', attempted: '已尝试', unattempted: '未开始' }
const statusIcons: Record<keyof typeof statusLabels, OjIconName> = {
  solved: 'check-circle',
  attempted: 'clock',
  unattempted: 'circle',
}
const id = computed(() => String(route.params.listId ?? ''))
const page = computed(() => {
  const value = Number(route.query.page)
  return Number.isInteger(value) && value >= 1 && value <= 1_000_000 ? value : 1
})
const items = ref<FeaturedListSummary[]>([])
const detail = ref<FeaturedListDetail | null>(null)
const loading = ref(false)
const error = ref('')

const progressPercent = computed(() => {
  if (!detail.value || detail.value.solved === null || !detail.value.total) return 0
  return Math.min(100, Math.round((detail.value.solved / detail.value.total) * 100))
})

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
    <header class="featured-head page-head oj-stagger" style="--stagger: 0">
      <div>
        <router-link v-if="id" :to="{ name: 'featured-lists' }" class="back-link">← 全部精选题单</router-link>
        <div class="title-row">
          <span class="head-icon" aria-hidden="true">
            <OjIcon name="bookmark" :size="19" />
          </span>
          <h1 class="page-title">{{ detail?.list.name ?? '精选题单' }}</h1>
        </div>
      </div>
      <router-link
        v-if="detail?.next_problem"
        class="oj-button oj-button--primary"
        :to="{ name: 'problem-detail', params: { slug: detail.next_problem.slug } }"
      >
        <span>继续做题</span>
        <OjIcon name="arrow-up-right" :size="15" />
      </router-link>
    </header>
    <div v-if="error" class="panel" role="alert">
      {{ error }}
      <button class="oj-button" @click="load">重试</button>
    </div>
    <LoadingSkeleton v-else-if="loading" variant="cards" label="正在加载" :rows="4" />
    <template v-else-if="detail">
      <div class="panel oj-stagger" style="--stagger: 1">
        <div v-if="detail.solved !== null" class="progress">
          <span class="progress-text">已通过 <strong>{{ detail.solved }} / {{ detail.total }}</strong> 题</span>
          <div
            class="oj-progress-track progress-track"
            role="progressbar"
            aria-label="题单进度"
            :aria-valuenow="detail.solved"
            :aria-valuemax="detail.total || 1"
          >
            <div class="oj-progress-fill" :style="{ width: `${progressPercent}%` }" />
          </div>
        </div>
        <ul v-if="detail.items.length" class="entries">
          <li v-for="(problem, index) in detail.items" :key="problem.id" class="oj-stagger" :style="{ '--stagger': Math.min(index, 12) }">
            <router-link :to="{ name: 'problem-detail', params: { slug: problem.slug } }">{{ problem.title }}</router-link>
            <span v-if="problem.practice_status" class="status-pill" :data-status="problem.practice_status">
              <OjIcon :name="statusIcons[problem.practice_status]" :size="13" />
              <span>{{ statusLabels[problem.practice_status] }}</span>
            </span>
          </li>
        </ul>
        <p v-else class="empty-text">{{ detail.total ? '这一页没有题目。' : '题单暂时没有公开题目。' }}</p>
      </div>
      <nav v-if="page > 1 || detail.total > detail.page_size" class="pagination" aria-label="题单分页">
        <button class="oj-button" :disabled="page === 1" @click="changePage(page - 1)">上一页</button>
        <span>第 {{ page }} 页</span>
        <button class="oj-button" :disabled="page * detail.page_size >= detail.total" @click="changePage(page + 1)">下一页</button>
      </nav>
    </template>
    <ul v-else-if="items.length" class="catalog">
      <li v-for="(list, index) in items" :key="list.id" class="oj-stagger" :style="{ '--stagger': Math.min(index, 12) }">
        <router-link :to="{ name: 'featured-lists', params: { listId: list.id } }" class="oj-card-interactive catalog-card">
          <div class="catalog-top">
            <span class="catalog-icon" aria-hidden="true"><OjIcon name="bookmark" :size="16" /></span>
            <OjIcon name="arrow-up-right" :size="16" class="catalog-arrow" />
          </div>
          <strong>{{ list.name }}</strong>
          <span>{{ list.total }} 题</span>
        </router-link>
      </li>
    </ul>
    <p v-else class="empty-text">暂无精选题单。</p>
  </section>
</template>

<style scoped>
.featured {
  max-width: 900px;
  margin: 0 auto;
}

.featured-head,
.entries li,
.pagination {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}

.featured-head {
  margin-bottom: 22px;
  flex-wrap: wrap;
}

.back-link {
  display: inline-block;
  margin-bottom: 8px;
  font-size: 0.85rem;
  font-weight: 600;
  text-decoration: none;
}

.back-link:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}

.title-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.head-icon {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: 11px;
  background: var(--accent-soft);
  color: var(--accent-strong);
  flex-shrink: 0;
}

.catalog,
.entries {
  list-style: none;
  padding: 0;
  margin: 0;
}

.catalog {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr));
  gap: 14px;
}

.catalog-card,
.panel {
  display: block;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 18px 20px;
  box-shadow: var(--shadow-sm);
}

.catalog-card {
  color: inherit;
  text-decoration: none;
}

.catalog-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.catalog-icon {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 9px;
  background: var(--accent-soft);
  color: var(--accent-strong);
}

.catalog-arrow {
  color: var(--muted);
  transition: transform var(--dur-fast) var(--ease-spring), color var(--dur-fast) ease;
}

.catalog-card:hover .catalog-arrow {
  color: var(--accent-strong);
  transform: translate(2px, -2px);
}

.catalog-card strong,
.catalog-card span {
  display: block;
  overflow-wrap: anywhere;
}

.catalog-card strong {
  font-size: 1.02rem;
  font-weight: 750;
}

.catalog-card > span {
  margin-top: 6px;
  color: var(--muted);
  font-size: 0.85rem;
}

.entries li {
  padding: 12px 0;
}

.entries li + li {
  border-top: 1px solid var(--line);
}

.entries a {
  color: var(--ink);
  font-weight: 600;
  text-decoration: none;
  overflow-wrap: anywhere;
}

.entries a:hover {
  color: var(--accent-strong);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 10px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--subtle);
  color: var(--muted);
  font-size: 0.75rem;
  font-weight: 650;
  flex-shrink: 0;
}

.status-pill[data-status='solved'] {
  color: var(--easy);
  background: var(--easy-bg);
  border-color: var(--easy-border);
}

.status-pill[data-status='attempted'] {
  color: var(--medium);
  background: var(--medium-bg);
  border-color: var(--medium-border);
}

.progress {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin: 0 0 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line);
}

.progress-text {
  color: var(--muted);
  font-size: 0.875rem;
}

.progress-text strong {
  color: var(--accent-strong);
  font-family: var(--mono);
}

.progress-track {
  width: min(220px, 100%);
}

.empty-text {
  color: var(--muted);
}

.pagination {
  justify-content: flex-end;
  margin-top: 18px;
  color: var(--muted);
  font-size: 0.875rem;
}
</style>
