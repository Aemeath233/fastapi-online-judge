<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import {
  createStudyList, getStudyMembership, setStudyMembership, type StudyListMembership,
} from '@/api/studyLists'
import OjIcon from '@/components/OjIcon.vue'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{ problemId: string }>()
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const entries = shallowRef<StudyListMembership[]>([])
const loading = ref(false)
const pending = ref<string | null>(null)
const open = ref(false)
const listName = ref('')
const error = ref('')
let generation = 0
let disposed = false

const favorite = computed(() => entries.value.find((entry) => entry.id === 'favorites')?.added ?? false)
const custom = computed(() => entries.value.filter((entry) => entry.id !== 'favorites'))

function scope() {
  const ticket = generation
  const id = props.problemId
  const user = auth.user?.id
  const session = auth.sessionGeneration
  return () => !disposed && ticket === generation && id === props.problemId &&
    user === auth.user?.id && session === auth.sessionGeneration
}

function requiresLogin() {
  if (auth.isAuthenticated) return false
  void router.push({ name: 'login', query: { next: route.fullPath } })
  return true
}

async function load() {
  if (!auth.isAuthenticated || loading.value) return
  const current = scope()
  loading.value = true
  error.value = ''
  try {
    const data = await getStudyMembership(props.problemId, { notifyUnauthorized: current })
    if (current()) entries.value = data.items
  } catch (cause) {
    if (current()) error.value = cause instanceof ApiError ? cause.message : '加载题单失败'
  } finally {
    if (current()) loading.value = false
  }
}

function showLists() {
  if (requiresLogin()) return
  open.value = true
  void load()
}

async function toggle(id: string, added: boolean) {
  if (requiresLogin() || loading.value || pending.value) return
  if (!entries.value.some((entry) => entry.id === id)) {
    await load()
    return
  }
  const current = scope()
  const problemId = props.problemId
  pending.value = id
  error.value = ''
  try {
    await auth.write((csrf) => current()
      ? setStudyMembership(id, problemId, added, csrf, { notifyUnauthorized: current })
      : Promise.resolve())
    if (current()) entries.value = entries.value.map((entry) =>
      entry.id === id ? { ...entry, added } : entry)
  } catch (cause) {
    if (current()) error.value = cause instanceof ApiError ? cause.message : '更新题单失败'
  } finally {
    if (current()) pending.value = null
  }
}

async function createAndAdd() {
  const name = listName.value.trim()
  if (!name || loading.value || pending.value) return
  const current = scope()
  const body = { name, problem_id: props.problemId }
  pending.value = 'create'
  error.value = ''
  try {
    const added = await auth.write((csrf) => current()
      ? createStudyList(body, csrf, { notifyUnauthorized: current })
      : Promise.resolve(null))
    if (!current() || !added) return
    entries.value = [...entries.value, { id: added.id, name: added.name, added: true }]
    listName.value = ''
  } catch (cause) {
    if (current()) error.value = cause instanceof ApiError ? cause.message : '创建题单失败'
  } finally {
    if (current()) pending.value = null
  }
}

watch([() => props.problemId, () => auth.user?.id, () => auth.sessionGeneration], () => {
  generation += 1
  open.value = false
  loading.value = false
  pending.value = null
  entries.value = []
  listName.value = ''
  error.value = ''
  void load()
}, { immediate: true })

onBeforeUnmount(() => { disposed = true })
</script>

<template>
  <div class="study-actions">
    <button type="button" class="oj-button oj-pressable star" :aria-pressed="favorite"
      :disabled="loading || pending !== null" @click="toggle('favorites', !favorite)">
      <span class="star-glyph" aria-hidden="true">{{ favorite ? '★' : '☆' }}</span>{{ favorite ? '已收藏' : '收藏' }}
    </button>
    <button type="button" class="oj-button oj-pressable" @click="showLists"><OjIcon name="bookmark" :size="14" />加入题单</button>
    <p v-if="error && !open" class="error" role="alert">{{ error }}</p>
    <el-dialog v-model="open" title="加入题单" width="min(460px, calc(100vw - 32px))">
      <p v-if="loading" role="status">正在读取题单…</p>
      <p v-else-if="!custom.length && !error" class="hint">还没有自建题单。可以在下方新建，当前题目会自动加入。</p>
      <div v-if="custom.length" class="choices">
        <label v-for="item in custom" :key="item.id" class="choice">
          <input type="checkbox" :checked="item.added" :disabled="loading || pending !== null"
            @change="(event) => { (event.target as HTMLInputElement).checked = item.added; void toggle(item.id, !item.added) }" />
          {{ item.name }}
        </label>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <form class="create" @submit.prevent="createAndAdd">
        <label class="create-field">新题单名称
          <input v-model="listName" maxlength="40" required :disabled="pending !== null" />
        </label>
        <button class="oj-button oj-button--primary" type="submit"
          :disabled="loading || pending !== null || !listName.trim()">新建并加入</button>
      </form>
      <template #footer>
        <router-link class="oj-button" :to="{ name: 'study-lists' }">我的题单</router-link>
        <button class="oj-button" type="button" @click="open = false">完成</button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.study-actions,
.create {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 8px;
}

.study-actions :deep(.oj-button) {
  cursor: pointer;
}

.star {
  gap: 6px;
  transition: background-color 0.16s var(--ease-out), border-color 0.16s var(--ease-out), color 0.16s var(--ease-out);
}

.star-glyph {
  font-size: 16px;
  line-height: 1;
  transition: transform 0.24s var(--ease-spring);
}

.star[aria-pressed='true'] {
  color: var(--warn);
  border-color: color-mix(in srgb, var(--warn) 40%, transparent);
  background: var(--warn-soft);
}

.star[aria-pressed='true'] .star-glyph {
  transform: scale(1.18);
}

.choices {
  display: grid;
  gap: 6px;
  max-height: 230px;
  overflow: auto;
  margin-bottom: 14px;
}

.choice {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 38px;
  padding: 6px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface);
  cursor: pointer;
  overflow-wrap: anywhere;
  transition: background-color 0.16s var(--ease-out), border-color 0.16s var(--ease-out);
}

.choice:hover {
  background: var(--subtle);
  border-color: var(--line-strong);
}

.choice input {
  accent-color: var(--accent);
}

.create-field {
  display: grid;
  flex: 1 1 160px;
  gap: 4px;
  min-width: 0;
  font-size: 13px;
  font-weight: 500;
}

.create-field input {
  box-sizing: border-box;
  width: 100%;
  min-height: 40px;
  padding: 6px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
  transition: border-color 0.16s var(--ease-out), box-shadow 0.16s var(--ease-out);
}

.create-field input:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.hint,
.error {
  margin: 0 0 8px;
  font-size: .8125rem;
}

.error {
  color: var(--danger);
}

.study-actions .error {
  flex-basis: 100%;
}

.oj-button:disabled {
  opacity: .55;
}
</style>
