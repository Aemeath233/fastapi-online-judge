<script setup lang="ts">
import { ElMessageBox } from 'element-plus'
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'

import { ApiError } from '@/api/http'
import { renderSolutionMarkdown } from '@/api/markdown'
import { deleteSolution, listSolutions, saveSolution, type SolutionItem, type SolutionPage } from '@/api/solutions'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import OjIcon from '@/components/OjIcon.vue'
import { useLatestRead } from '@/composables/latestRead'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{ slug: string; active: boolean; refreshKey: number }>()
const auth = useAuthStore()
const route = useRoute()
const data = shallowRef<SolutionPage | null>(null)
const loading = ref(false)
const loadError = ref('')
const writeError = ref('')
const pending = ref<'save' | 'delete' | null>(null)
const editing = ref(false)
const preview = ref(false)
const title = ref('')
const body = ref('')
const openId = ref<string | null>(null)
const solutionsRead = useLatestRead()
let disposed = false

const selected = computed(() => data.value?.items.find((row) => row.id === openId.value))
const postedHtml = computed(() => renderSolutionMarkdown(selected.value?.body_md ?? ''))
const previewHtml = computed(() => renderSolutionMarkdown(body.value))
const pages = computed(() => Math.ceil((data.value?.total ?? 0) / (data.value?.page_size ?? 10)))

function scope() {
  const slug = props.slug
  const user = auth.user?.id
  const session = auth.sessionGeneration
  return () => !disposed && props.slug === slug && auth.user?.id === user &&
    auth.sessionGeneration === session
}

async function load(page = data.value?.page ?? 1) {
  const owner = scope()
  const { current, options } = solutionsRead.begin(owner)
  loading.value = true
  loadError.value = ''
  try {
    const value = await listSolutions(props.slug, page, options.signal)
    if (current()) data.value = value
  } catch (error) {
    if (current()) loadError.value = error instanceof ApiError ? error.message : '无法加载题解'
  } finally {
    if (current()) loading.value = false
  }
}

function startEditing() {
  if (!data.value?.can_write || editing.value) return
  title.value = data.value.my_solution?.title ?? ''
  body.value = data.value.my_solution?.body_md ?? ''
  preview.value = false
  writeError.value = ''
  editing.value = true
}

async function publish() {
  if (pending.value || !data.value?.can_write || !title.value.trim() || !body.value.trim()) return
  const current = scope()
  const slug = props.slug
  const payload = { title: title.value.trim(), body_md: body.value }
  pending.value = 'save'
  writeError.value = ''
  try {
    const solution = await auth.write((csrf) => current()
      ? saveSolution(slug, payload, csrf, { notifyUnauthorized: current })
      : Promise.resolve(null))
    if (!current() || !solution) return
    editing.value = false
    openId.value = solution.id
    await load(data.value?.my_solution ? data.value.page : 1)
  } catch (error) {
    if (current()) writeError.value = error instanceof ApiError ? error.message : '无法保存题解'
  } finally {
    if (current()) pending.value = null
  }
}

function canDelete(solution: SolutionItem): boolean {
  return auth.isAdmin || auth.user?.id === solution.author.id
}

async function remove(solution: SolutionItem) {
  if (pending.value || !canDelete(solution)) return
  const current = scope()
  const slug = props.slug
  pending.value = 'delete'
  writeError.value = ''
  try {
    const confirmed = await ElMessageBox.confirm('删除后将从题解列表移除。', '删除题解', {
      type: 'warning',
      confirmButtonText: '删除题解',
      cancelButtonText: '取消',
    }).then(() => true, () => false)
    if (!confirmed || !current()) return
    await auth.write((csrf) => current()
      ? deleteSolution(slug, solution.id, csrf, { notifyUnauthorized: current })
      : Promise.resolve())
    if (!current()) return
    if (data.value?.my_solution?.id === solution.id) editing.value = false
    openId.value = null
    const page = data.value?.page ?? 1
    await load(data.value?.items.length === 1 ? Math.max(1, page - 1) : page)
  } catch (error) {
    if (current()) writeError.value = error instanceof ApiError ? error.message : '无法删除题解'
  } finally {
    if (current()) pending.value = null
  }
}

function formatDate(value: string): string {
  return new Date(value).toLocaleDateString('zh-CN')
}

watch([() => props.slug, () => auth.user?.id, () => auth.sessionGeneration], () => {
  solutionsRead.cancel()
  data.value = null
  loading.value = false
  pending.value = null
  loadError.value = ''
  writeError.value = ''
  editing.value = false
  title.value = ''
  body.value = ''
  openId.value = null
  if (props.active) void load(1)
}, { immediate: true })

watch([() => props.active, () => props.refreshKey], () => {
  if (props.active) void load()
  else { solutionsRead.cancel(); loading.value = false }
})

onBeforeUnmount(() => { disposed = true })
</script>

<template>
  <div class="solutions">
    <div class="solutions-head">
      <h2>
        <OjIcon name="book" :size="18" />
        <span>题解</span>
        <span v-if="data" class="count">{{ data.total }} 篇</span>
      </h2>
      <button
        v-if="data?.can_write && !editing"
        type="button" class="oj-button oj-button--primary oj-pressable" @click="startEditing"
      >
        {{ data.my_solution ? '编辑我的题解' : '写题解' }}
      </button>
    </div>
    <p v-if="data && !auth.user" class="hint">
      <router-link :to="{ name: 'login', query: { next: route.fullPath } }">登录</router-link>并通过这道题后可以发布题解。
    </p>
    <p v-else-if="data && !data.can_write" class="hint">通过这道练习题后可以发布题解。</p>

    <form v-if="editing" class="composer oj-fade-up" @submit.prevent="publish">
      <label>
        标题
        <input v-model="title" maxlength="100" required :disabled="pending !== null" />
      </label>
      <button type="button" class="oj-button preview-toggle" :aria-pressed="preview" @click="preview = !preview">
        {{ preview ? '继续编辑' : '预览' }}
      </button>
      <div v-if="preview" class="markdown body-preview" v-html="previewHtml" />
      <label v-else>
        题解正文（Markdown）
        <textarea v-model="body" rows="8" maxlength="12000" :disabled="pending !== null"
          placeholder="可以写解题思路、复杂度和代码。" />
      </label>
      <div class="composer-actions">
        <button type="button" class="oj-button" :disabled="pending !== null" @click="editing = false">取消</button>
        <button type="submit" class="oj-button oj-button--primary oj-pressable"
          :disabled="pending !== null || !title.trim() || !body.trim()">
          {{ pending === 'save' ? '正在保存…' : data?.my_solution ? '保存修改' : '发布题解' }}
        </button>
      </div>
    </form>

    <p v-if="writeError" class="error" role="alert">{{ writeError }}</p>
    <div v-if="loading" class="loading-box" role="status">
      <LoadingSkeleton label="正在加载题解" :rows="3" />
    </div>
    <div v-if="loadError" class="load-error">
      <p class="error" role="alert">{{ loadError }}</p>
      <button type="button" class="oj-button" @click="load()">重试</button>
    </div>
    <p v-else-if="data && !data.items.length" class="hint empty">还没有题解。</p>

    <div v-if="data?.items.length" class="solution-list oj-stagger">
      <article v-for="solution in data?.items" :key="solution.id" class="solution-item" :class="{ 'is-open': solution.id === openId }">
        <h3>
          <button type="button" class="solution-title" :aria-expanded="solution.id === openId"
            :aria-controls="`solution-${solution.id}`" @click="openId = openId === solution.id ? null : solution.id">
            <span>{{ solution.title }}</span>
            <OjIcon name="chevron-down" :size="16" class="chevron" />
          </button>
        </h3>
        <div class="byline">
          <span class="author-chip">
            <span class="author-avatar" aria-hidden="true">{{ solution.author.nickname.slice(0, 1).toUpperCase() }}</span>
            <router-link v-if="solution.author.role === 'user'" :to="`/users/${solution.author.username}`">
              {{ solution.author.nickname }}
            </router-link>
            <span v-else>{{ solution.author.nickname }}</span>
          </span>
          <time :datetime="solution.updated_at">{{ formatDate(solution.updated_at) }}</time>
        </div>
        <div v-if="solution.id === openId" :id="`solution-${solution.id}`" class="solution-content oj-fade-up">
          <div class="markdown" v-html="postedHtml" />
          <button v-if="canDelete(solution)" type="button" class="oj-button remove"
            :disabled="pending !== null" @click="remove(solution)">删除题解</button>
        </div>
      </article>
    </div>

    <div v-if="data && pages > 1" class="pagination">
      <button type="button" class="oj-button" :disabled="loading || data.page === 1"
        @click="load(data.page - 1)">上一页</button>
      <span>{{ data.page }} / {{ pages }}</span>
      <button type="button" class="oj-button" :disabled="loading || data.page >= pages"
        @click="load(data.page + 1)">下一页</button>
    </div>
  </div>
</template>

<style scoped>
.solutions {
  min-width: 0;
}

.solutions-head,
.byline,
.composer-actions,
.pagination {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
}

.solutions-head {
  justify-content: space-between;
}

.solutions-head h2 {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: 1.125rem;
}

.count {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--subtle);
  border: 1px solid var(--line);
  color: var(--muted);
  font-size: .75rem;
  font-weight: 600;
}

.hint,
.byline,
.pagination {
  color: var(--muted);
  font-size: .8125rem;
  font-weight: 400;
}

.hint,
.error {
  margin: 10px 0;
}

.error,
.remove {
  color: var(--danger);
}

.loading-box {
  margin: 14px 0;
}

.empty {
  padding: 24px 16px;
  border: 1px dashed var(--line);
  border-radius: var(--radius);
  text-align: center;
}

.solution-list {
  display: grid;
  gap: 10px;
  margin-top: 12px;
}

.solution-item {
  padding: 14px 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  transition: border-color 0.18s var(--ease-out), box-shadow 0.18s var(--ease-out);
}

.solution-item:hover,
.solution-item.is-open {
  border-color: var(--line-strong);
  box-shadow: var(--shadow-xs);
}

.solution-item h3 {
  margin: 0 0 6px;
}

.solution-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  padding: 0;
  border: 0;
  background: none;
  color: var(--ink);
  text-align: start;
  font-size: 1rem;
  font-weight: 650;
  overflow-wrap: anywhere;
  cursor: pointer;
  transition: color 0.16s var(--ease-out);
}

.solution-title .chevron {
  flex: none;
  color: var(--muted);
  transition: transform 0.2s var(--ease-out), color 0.16s var(--ease-out);
}

.solution-title:hover,
.solution-title[aria-expanded='true'] {
  color: var(--accent-strong);
}

.solution-title[aria-expanded='true'] .chevron {
  transform: rotate(180deg);
  color: var(--accent-strong);
}

.author-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.author-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-size: 11px;
  font-weight: 700;
}

.byline a {
  color: inherit;
  text-decoration: none;
}

.byline a:hover {
  color: var(--accent-strong);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.solution-content {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  min-width: 0;
}

.solutions .markdown {
  overflow-x: auto;
}

.composer {
  display: grid;
  gap: 12px;
  margin-block: 16px;
  padding: 14px 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--subtle);
}

.composer > .preview-toggle {
  justify-self: start;
}

.composer label {
  display: grid;
  gap: 5px;
  min-width: 0;
  font-size: .875rem;
  font-weight: 500;
}

.composer :is(input, textarea) {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  padding: 9px 11px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  font-weight: 400;
  transition: border-color 0.16s var(--ease-out), box-shadow 0.16s var(--ease-out);
}

.composer :is(input, textarea):focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.composer textarea {
  resize: vertical;
  font-family: var(--mono);
}

.composer-actions,
.pagination {
  justify-content: flex-end;
}

.body-preview,
.solutions :deep(.markdown > :first-child) {
  margin-top: 0;
}

.remove {
  margin-top: 10px;
}

.oj-button:disabled {
  opacity: .5;
}
</style>
