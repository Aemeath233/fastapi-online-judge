<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onBeforeUnmount, ref, watch } from 'vue'

import { deleteFeaturedList, listFeaturedLists, saveFeaturedList, type FeaturedListSummary } from '@/api/featuredLists'
import { ApiError } from '@/api/http'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import OjIcon from '@/components/OjIcon.vue'
import { useLatestRead } from '@/composables/latestRead'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const reads = useLatestRead()
const items = ref<FeaturedListSummary[]>([])
const editing = ref<string | null>(null)
const name = ref('')
const loading = ref(false)
const busy = ref(false)
const error = ref('')
let active = true

function ownsScope(generation: number) {
  return active && auth.isAdmin && auth.sessionGeneration === generation
}

async function load() {
  const generation = auth.sessionGeneration
  if (!ownsScope(generation)) return
  const read = reads.begin(() => ownsScope(generation))
  loading.value = true
  error.value = ''
  try {
    const result = await listFeaturedLists(read.options, true)
    if (read.current()) items.value = result.items
  } catch (cause) {
    if (read.current()) error.value = cause instanceof ApiError ? cause.message : '读取题单失败'
  } finally {
    if (read.current()) loading.value = false
  }
}

function edit(item?: FeaturedListSummary) {
  editing.value = item?.id ?? null
  name.value = item?.name ?? ''
}

async function change(remove?: FeaturedListSummary) {
  const generation = auth.sessionGeneration
  const valid = () => ownsScope(generation)
  const title = name.value.trim()
  const target = editing.value
  if (!valid() || busy.value || loading.value || (!remove && !title)) return
  if (remove && !window.confirm(`删除「${remove.name}」？题目会保留。`)) return
  busy.value = true
  error.value = ''
  try {
    const options = { notifyUnauthorized: valid }
    await auth.write(async (csrf) => {
      if (!valid()) return
      if (remove) {
        await deleteFeaturedList(remove.id, csrf, options)
      } else {
        await saveFeaturedList(target, title, csrf, options)
      }
    })
    if (!valid()) return
    if (!remove || remove.id === editing.value) edit()
    await load()
  } catch (cause) {
    if (valid()) error.value = cause instanceof ApiError ? cause.message : '操作失败，请重试'
  } finally {
    if (valid()) busy.value = false
  }
}

async function copy(id: string) {
  try {
    await navigator.clipboard.writeText(id)
    ElMessage.success('已复制题单编号')
  } catch {
    ElMessage.warning('复制失败，请手动选择编号')
  }
}

watch([() => auth.sessionGeneration, () => auth.isAdmin], () => {
  reads.cancel()
  items.value = []
  error.value = ''
  loading.value = false
  busy.value = false
  edit()
  void load()
}, { immediate: true })

onBeforeUnmount(() => { active = false })
</script>

<template>
  <section class="featured-admin oj-fade-up">
    <header class="admin-head">
      <div class="head-title">
        <h1 class="page-title"><OjIcon name="sparkles" :size="20" />精选题单</h1>
        <p class="meta">维护首页和题库筛选的精选题单集合。</p>
      </div>
      <router-link class="oj-button oj-pressable" :to="{ name: 'featured-lists' }">查看精选题单</router-link>
    </header>
    <form class="editor" @submit.prevent="change()">
      <label>
        <span>题单名称</span>
        <el-input v-model="name" maxlength="40" required :disabled="busy" placeholder="例如：高频入门 50 题" />
      </label>
      <el-button native-type="submit" class="oj-pressable" type="primary" :loading="busy" :disabled="!name.trim() || loading">
        {{ editing ? '保存名称' : '创建题单' }}
      </el-button>
      <el-button v-if="editing" :disabled="busy" @click="edit()">取消</el-button>
    </form>
    <p v-if="error" class="error" role="alert">{{ error }} <el-button size="small" @click="load">刷新列表</el-button></p>
    <LoadingSkeleton v-if="loading" label="正在加载精选题单" :rows="3" />
    <ul v-else-if="items.length" class="rows oj-stagger">
      <li v-for="item in items" :key="item.id">
        <div class="information">
          <router-link class="list-name" :to="{ name: 'featured-lists', params: { listId: item.id } }">{{ item.name }}</router-link>
          <span>编号 <code class="id-pill">{{ item.id }}</code> · {{ item.total }} 道公开题</span>
        </div>
        <div class="actions">
          <el-button size="small" @click="copy(item.id)">复制编号</el-button>
          <el-button size="small" :disabled="busy" @click="edit(item)">改名</el-button>
          <el-button size="small" :disabled="busy" type="danger" text @click="change(item)">删除</el-button>
        </div>
      </li>
    </ul>
    <p v-else-if="!error" class="empty-hint">还没有精选题单。</p>
  </section>
</template>

<style scoped>
.featured-admin { max-width: 880px; margin: 0 auto; }
.admin-head, .editor, .rows li, .actions { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.admin-head, .rows li { justify-content: space-between; }
.head-title .page-title { display: inline-flex; align-items: center; gap: 8px; margin: 0 0 4px; }
.meta { margin: 0; color: var(--muted); font-size: 13px; }
.editor {
  margin: 16px 0;
  padding: 16px 18px;
  align-items: flex-end;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  box-shadow: var(--shadow-xs);
}
.editor label { width: min(320px, 100%); }
.editor label span { display: block; margin-bottom: 6px; font-size: 13px; font-weight: 500; color: var(--ink-secondary); }
.rows {
  padding: 0;
  margin: 0;
  list-style: none;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  box-shadow: var(--shadow-xs);
  overflow: hidden;
}
.rows li {
  padding: 14px 18px;
  transition: background-color 0.16s var(--ease-out);
}
.rows li:hover { background: var(--subtle); }
.rows li + li { border-top: 1px solid var(--line); }
.actions :deep(.el-button + .el-button), .editor :deep(.el-button + .el-button) { margin-left: 0; }
.information { display: grid; gap: 4px; min-width: 0; overflow-wrap: anywhere; }
.list-name { font-weight: 600; color: var(--ink); text-decoration: none; }
.list-name:hover { color: var(--accent-strong); }
.information span { color: var(--muted); font-size: .8125rem; }
.id-pill {
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--subtle);
  border: 1px solid var(--line);
  font-family: var(--mono);
  font-size: 12px;
  color: var(--ink-secondary);
}
.empty-hint { color: var(--muted); text-align: center; padding: 24px 0; }
.error { color: var(--danger); }
</style>
