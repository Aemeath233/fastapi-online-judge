<script setup lang="ts">
import { ElMessageBox } from 'element-plus'
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import {
  createStudyList, deleteStudyList, getStudyList, getStudyLists, renameStudyList,
  setStudyMembership, type StudyListDetail, type StudyListSummary,
} from '@/api/studyLists'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import OjIcon, { type OjIconName } from '@/components/OjIcon.vue'
import { useLatestRead } from '@/composables/latestRead'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const listId = computed(() => String(route.params.listId || 'favorites'))
const summaries = shallowRef<StudyListSummary[]>([])
const detail = shallowRef<StudyListDetail | null>(null)
const loading = ref(false)
const loadError = ref('')
const actionError = ref('')
const busy = ref(false)
const nameDialog = ref(false)
const dialogMode = ref<'create' | 'rename'>('create')
const name = ref('')
let generation = 0
const studyRead = useLatestRead()

const captions = { solved: '已通过', attempted: '已尝试', unattempted: '未开始' }
const captionIcons: Record<keyof typeof captions, OjIconName> = {
  solved: 'check-circle',
  attempted: 'clock',
  unattempted: 'circle',
}
const pages = computed(() => Math.ceil((detail.value?.total ?? 0) / (detail.value?.page_size ?? 20)))

const progressPercent = computed(() => {
  if (!detail.value || !detail.value.list.total) return 0
  return Math.min(100, Math.round((detail.value.list.solved / detail.value.list.total) * 100))
})

function scope() {
  const ticket = generation
  const user = auth.user?.id
  const session = auth.sessionGeneration
  const id = listId.value
  return () => ticket === generation && auth.user?.id === user &&
    auth.sessionGeneration === session && listId.value === id
}

function listLocation(id: string) {
  return { name: 'study-lists', params: { listId: id === 'favorites' ? '' : id } }
}

async function load(page = 1, refreshLists = true) {
  if (!auth.isAuthenticated) return
  const owner = scope()
  const { current, options } = studyRead.begin(owner)
  const id = listId.value
  loading.value = true
  loadError.value = ''
  try {
    if (refreshLists) {
      const data = await getStudyLists(options)
      if (!current()) return
      summaries.value = data.items
    }
    const data = await getStudyList(id, page, options)
    if (!current()) return
    detail.value = data
    summaries.value = summaries.value.map((item) => item.id === id ? data.list : item)
  } catch (cause) {
    if (current()) loadError.value = cause instanceof ApiError ? cause.message : '读取题单失败'
  } finally {
    if (current()) loading.value = false
  }
}

function switchList(event: Event) {
  void router.push(listLocation((event.target as HTMLSelectElement).value))
}

function openName(mode: 'create' | 'rename') {
  if (busy.value) return
  dialogMode.value = mode
  name.value = mode === 'rename' ? detail.value?.list.name ?? '' : ''
  actionError.value = ''
  nameDialog.value = true
}

async function saveName() {
  const proposed = name.value.trim()
  if (!proposed || busy.value) return
  const current = scope()
  const mode = dialogMode.value
  const id = listId.value
  busy.value = true
  actionError.value = ''
  try {
    if (mode === 'create') {
      const result = await auth.write((csrf) => current()
        ? createStudyList({ name: proposed }, csrf, { notifyUnauthorized: current })
        : Promise.resolve(null))
      if (!current() || !result) return
      nameDialog.value = false
      await router.push(listLocation(result.id))
    } else {
      await auth.write((csrf) => current()
        ? renameStudyList(id, proposed, csrf, { notifyUnauthorized: current })
        : Promise.resolve())
      if (!current()) return
      nameDialog.value = false
      await load(detail.value?.page)
    }
  } catch (cause) {
    if (current()) actionError.value = cause instanceof ApiError ? cause.message : '保存题单失败'
  } finally {
    if (current()) busy.value = false
  }
}

async function removeList() {
  if (!detail.value || listId.value === 'favorites' || busy.value) return
  const current = scope()
  const id = listId.value
  busy.value = true
  actionError.value = ''
  try {
    const confirmed = await ElMessageBox.confirm(`删除「${detail.value.list.name}」？`, '删除题单', {
      type: 'warning', confirmButtonText: '删除题单', cancelButtonText: '取消',
    }).then(() => true, () => false)
    if (!confirmed || !current()) return
    await auth.write((csrf) => current()
      ? deleteStudyList(id, csrf, { notifyUnauthorized: current })
      : Promise.resolve())
    if (current()) await router.replace(listLocation('favorites'))
  } catch (cause) {
    if (current()) actionError.value = cause instanceof ApiError ? cause.message : '删除题单失败'
  } finally {
    if (current()) busy.value = false
  }
}

async function removeProblem(problemId: string) {
  if (!detail.value || busy.value || loading.value) return
  const current = scope()
  const id = listId.value
  const page = detail.value.items.length === 1 ? Math.max(1, detail.value.page - 1) : detail.value.page
  busy.value = true
  actionError.value = ''
  try {
    await auth.write((csrf) => current()
      ? setStudyMembership(id, problemId, false, csrf, { notifyUnauthorized: current })
      : Promise.resolve())
    if (current()) await load(page, false)
  } catch (cause) {
    if (current()) actionError.value = cause instanceof ApiError ? cause.message : '移除题目失败'
  } finally {
    if (current()) busy.value = false
  }
}

watch([listId, () => auth.user?.id, () => auth.sessionGeneration], () => {
  generation += 1
  studyRead.cancel()
  summaries.value = []
  detail.value = null
  loading.value = false
  busy.value = false
  nameDialog.value = false
  loadError.value = ''
  actionError.value = ''
  void load()
}, { immediate: true })

onBeforeUnmount(() => { generation += 1 })
</script>

<template>
  <section class="study-lists">
    <header class="page-head lists-head oj-stagger" style="--stagger: 0">
      <div>
        <router-link class="parent-link" :to="{ name: 'profile' }">← 个人中心</router-link>
        <h1 class="page-title">我的题单</h1>
      </div>
      <button type="button" class="oj-button oj-button--primary" :disabled="busy" @click="openName('create')">
        <OjIcon name="bookmark" :size="15" />
        <span>新建题单</span>
      </button>
    </header>

    <div class="layout oj-stagger" style="--stagger: 1">
      <nav v-if="summaries.length" class="list-nav" aria-label="题单">
        <router-link
          v-for="item in summaries"
          :key="item.id"
          class="list-link"
          :aria-current="item.id === listId ? 'page' : undefined"
          :to="listLocation(item.id)"
        >
          <span>{{ item.name }}</span><span class="numbers">{{ item.solved }}/{{ item.total }}</span>
        </router-link>
      </nav>
      <label v-if="summaries.length" class="mobile-select">
        选择题单
        <select :value="listId" @change="switchList">
          <option v-if="!summaries.some((item) => item.id === listId)" :value="listId" disabled>题单不可用</option>
          <option v-for="item in summaries" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>

      <div class="list-body">
        <LoadingSkeleton v-if="loading && !detail" label="正在读取题单…" :rows="4" />
        <div v-if="loadError" class="feedback">
          <p class="error" role="alert">{{ loadError }}</p>
          <button type="button" class="oj-button" @click="load(detail?.page)">重试</button>
        </div>
        <p v-if="actionError && !nameDialog" class="error" role="alert">{{ actionError }}</p>
        <template v-if="detail">
          <header class="detail-head">
            <div>
              <h2>{{ detail.list.name }}</h2>
              <p class="progress-label">已通过 <strong>{{ detail.list.solved }} / {{ detail.list.total }}</strong></p>
              <div
                class="oj-progress-track progress-track"
                role="progressbar"
                aria-label="题单通过进度"
                :aria-valuenow="detail.list.solved"
                :aria-valuemax="detail.list.total || 1"
              >
                <div class="oj-progress-fill" :style="{ width: `${progressPercent}%` }" />
              </div>
            </div>
            <div class="actions">
              <router-link
                v-if="detail.next_problem"
                class="oj-button oj-button--primary"
                :to="`/problems/${detail.next_problem.slug}`"
              >
                <span>做下一题</span>
                <OjIcon name="arrow-up-right" :size="14" />
              </router-link>
              <button v-if="listId !== 'favorites'" type="button" class="oj-button" :disabled="busy"
                @click="openName('rename')">改名</button>
              <button v-if="listId !== 'favorites'" type="button" class="oj-button danger" :disabled="busy"
                @click="removeList">删除题单</button>
            </div>
          </header>
          <div v-if="!detail.total" class="empty">
            <p>题单里还没有可练习的题目。</p>
            <router-link :to="{ name: 'problems' }">去题库挑题</router-link>
          </div>
          <p v-else-if="!detail.next_problem" class="completed">
            <OjIcon name="check-circle" :size="15" />
            <span>这份题单已全部通过。</span>
          </p>
          <ul v-if="detail.items.length" class="problem-rows">
            <li v-for="(problem, index) in detail.items" :key="problem.id" class="problem-row oj-stagger" :style="{ '--stagger': Math.min(index, 12) }">
              <router-link class="problem-link" :to="`/problems/${problem.slug}`">{{ problem.title }}</router-link>
              <span class="progress-status" :data-status="problem.practice_status">
                <OjIcon :name="captionIcons[problem.practice_status]" :size="13" />
                <span>{{ captions[problem.practice_status] }}</span>
              </span>
              <button type="button" class="oj-button remove" :disabled="busy || loading"
                :aria-label="`移除 ${problem.title}`" @click="removeProblem(problem.id)">移除</button>
            </li>
          </ul>
          <div v-if="pages > 1" class="pagination">
            <button type="button" class="oj-button" :disabled="loading || busy || detail.page === 1"
              @click="load(detail.page - 1, false)">上一页</button>
            <span>{{ detail.page }} / {{ pages }}</span>
            <button type="button" class="oj-button" :disabled="loading || busy || detail.page >= pages"
              @click="load(detail.page + 1, false)">下一页</button>
          </div>
        </template>
      </div>
    </div>

    <el-dialog
      v-model="nameDialog"
      :title="dialogMode === 'create' ? '新建题单' : '重命名题单'"
      width="min(430px, calc(100vw - 32px))"
    >
      <form class="name-form" @submit.prevent="saveName">
        <label>题单名称 <input v-model="name" maxlength="40" required :disabled="busy" /></label>
        <p v-if="actionError" class="error" role="alert">{{ actionError }}</p>
        <div class="actions">
          <button type="button" class="oj-button" :disabled="busy" @click="nameDialog = false">取消</button>
          <button type="submit" class="oj-button oj-button--primary" :disabled="busy || !name.trim()">保存题单</button>
        </div>
      </form>
    </el-dialog>
  </section>
</template>

<style scoped>
.lists-head, .detail-head, .actions, .pagination, .feedback {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
}

.lists-head, .detail-head {
  justify-content: space-between;
}

.parent-link {
  display: inline-block;
  margin-bottom: 6px;
  font-size: 0.85rem;
  font-weight: 600;
  text-decoration: none;
}

.parent-link:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}

.layout {
  display: grid;
  grid-template-columns: minmax(180px, 240px) minmax(0, 1fr);
  align-items: start;
  gap: 18px;
}

.list-nav, .list-body {
  min-width: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-sm);
}

.list-nav { padding: 8px; }
.list-body { padding: clamp(16px, 3vw, 24px); }
.mobile-select { display: none; }

.list-link {
  display: flex;
  justify-content: space-between;
  gap: 9px;
  min-height: 43px;
  align-items: center;
  padding: 6px 11px;
  border-radius: 9px;
  box-sizing: border-box;
  overflow-wrap: anywhere;
  color: var(--ink);
  text-decoration: none;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.list-link:hover { background: var(--subtle); }
.list-link > span:first-child { min-width: 0; }
.list-link[aria-current='page'] {
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-weight: 700;
}

.numbers, .progress-label, .pagination {
  color: var(--muted);
  font-size: 0.8125rem;
  font-variant-numeric: tabular-nums;
}

.numbers { flex: none; white-space: nowrap; }

.detail-head h2 {
  margin: 0;
  font-size: clamp(1.25rem, 2.6vw, 1.6rem);
  font-weight: 800;
  overflow-wrap: anywhere;
}

.detail-head > div:first-child { min-width: 0; }
.progress-label { margin: 5px 0 6px; }
.progress-label strong { color: var(--accent-strong); font-family: var(--mono); }
.progress-track { width: min(220px, 100%); }

.problem-rows {
  margin: 18px 0 0;
  padding: 0;
  list-style: none;
}

.problem-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  gap: 8px 14px;
  align-items: center;
  padding: 12px 0;
  border-top: 1px solid var(--line);
}

.problem-link {
  color: var(--ink);
  font-weight: 600;
  text-decoration: none;
  overflow-wrap: anywhere;
}

.problem-link:hover {
  color: var(--accent-strong);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.progress-status {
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
  white-space: nowrap;
}

.progress-status[data-status='solved'] {
  color: var(--easy);
  background: var(--easy-bg);
  border-color: var(--easy-border);
}

.progress-status[data-status='attempted'] {
  color: var(--medium);
  background: var(--medium-bg);
  border-color: var(--medium-border);
}

.completed {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 14px 0 0;
  padding: 6px 12px;
  border-radius: 999px;
  background: var(--easy-bg);
  border: 1px solid var(--easy-border);
  color: var(--easy);
  font-size: 0.85rem;
  font-weight: 650;
}

.remove { min-height: 34px; padding: 4px 11px; font-size: 0.8rem; }
.empty { margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--line); }
.empty p { color: var(--muted); }
.error, .danger { color: var(--danger); }
.pagination { justify-content: flex-end; margin-top: 14px; }
.name-form, .name-form label { display: grid; gap: 8px; }
.name-form .actions { justify-content: flex-end; }

.name-form input, .mobile-select select {
  box-sizing: border-box;
  width: 100%;
  min-height: 42px;
  padding: 6px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--surface);
  color: var(--ink);
}

@media (max-width: 710px) {
  .layout { grid-template-columns: minmax(0, 1fr); }
  .list-nav { display: none; }
  .mobile-select { display: grid; gap: 4px; font-size: 0.875rem; }
}
</style>
