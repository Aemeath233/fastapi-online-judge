<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onBeforeUnmount, ref, watch } from 'vue'

import { deleteFeaturedList, listFeaturedLists, saveFeaturedList, type FeaturedListSummary } from '@/api/featuredLists'
import { ApiError } from '@/api/http'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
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
  <section class="featured-admin">
    <header class="page-head">
      <h1 class="page-title">精选题单</h1>
      <router-link class="oj-button" :to="{ name: 'featured-lists' }">查看精选题单</router-link>
    </header>

    <div class="admin-surface">
      <form class="toolbar-form" @submit.prevent="change()">
        <el-input
          v-model="name"
          aria-label="题单名称"
          maxlength="40"
          required
          :disabled="busy"
          placeholder="输入题单名称，例如：高频入门 50 题…"
          class="name-input"
        />
        <el-button native-type="submit" type="primary" :loading="busy" :disabled="!name.trim() || loading">
          {{ editing ? '保存名称' : '创建题单' }}
        </el-button>
        <el-button v-if="editing" :disabled="busy" @click="edit()">取消</el-button>
      </form>

      <div v-if="error" class="error-bar" role="alert">
        <span>{{ error }}</span>
        <el-button size="small" @click="load">刷新列表</el-button>
      </div>

      <div v-if="loading" class="skeleton-wrap">
        <LoadingSkeleton label="正在加载精选题单" :rows="3" />
      </div>

      <ul v-else-if="items.length" class="rows">
        <li v-for="item in items" :key="item.id">
          <div class="information">
            <router-link class="list-name" :to="{ name: 'featured-lists', params: { listId: item.id } }">{{ item.name }}</router-link>
            <span class="row-meta">编号 <code class="id-pill">{{ item.id }}</code> · {{ item.total }} 道公开题</span>
          </div>
          <div class="actions">
            <el-button size="small" @click="copy(item.id)">复制编号</el-button>
            <el-button size="small" :disabled="busy" @click="edit(item)">改名</el-button>
            <el-button size="small" :disabled="busy" type="danger" text @click="change(item)">删除</el-button>
          </div>
        </li>
      </ul>

      <p v-else-if="!error" class="empty-hint">还没有精选题单。</p>
    </div>
  </section>
</template>

<style scoped>
.featured-admin {
  max-width: 960px;
}

.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}

.admin-surface {
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}

.toolbar-form {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--line);
}

.name-input {
  flex: 1 1 240px;
  max-width: 360px;
}

.toolbar-form :deep(.el-button + .el-button),
.actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.error-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--line);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 0.85rem;
}

.skeleton-wrap {
  padding: 16px;
}

.rows {
  padding: 0;
  margin: 0;
  list-style: none;
}

.rows li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 14px;
  padding: 12px 16px;
  transition: background-color var(--dur-fast) ease;
}

.rows li:hover {
  background: var(--subtle);
}

.rows li + li {
  border-top: 1px solid var(--line);
}

.actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.information {
  display: grid;
  gap: 3px;
  min-width: 0;
  overflow-wrap: anywhere;
}

.list-name {
  font-size: 0.9375rem;
  font-weight: 550;
  color: var(--ink);
  text-decoration: none;
}

.list-name:hover {
  color: var(--accent-strong);
}

.row-meta {
  color: var(--muted);
  font-size: 0.84rem;
  font-variant-numeric: tabular-nums;
}

.id-pill {
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--subtle);
  border: 1px solid var(--line);
  font-family: var(--mono);
  font-size: 0.8rem;
  font-variant-numeric: tabular-nums;
  color: var(--ink-secondary);
}

.empty-hint {
  margin: 0;
  padding: 28px 16px;
  color: var(--muted);
  font-size: 0.875rem;
  text-align: center;
}
</style>
