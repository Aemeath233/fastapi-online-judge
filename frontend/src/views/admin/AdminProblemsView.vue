<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import {
  DIFFICULTY_LABELS,
  PROBLEM_STATUS_LABELS,
  adminListProblems,
  createProblem,
  type AdminProblemDetail,
  type Difficulty,
  type ProblemStatus,
  type Visibility,
} from '@/api/problems'
import ProblemImportDialog from '@/components/ProblemImportDialog.vue'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const router = useRouter()

const loading = ref(false)
const errorMessage = ref('')
const items = ref<Awaited<ReturnType<typeof adminListProblems>>['items']>([])
const total = ref(0)

const filters = reactive<{
  q: string
  status: ProblemStatus | null
  visibility: Visibility | null
  page: number
  pageSize: number
}>({ q: '', status: null, visibility: null, page: 1, pageSize: 20 })

const dialogVisible = ref(false)
const importVisible = ref(false)
const submitting = ref(false)
const formError = ref('')
const form = reactive<{
  title: string
  slug: string
  difficulty: Difficulty
  visibility: Visibility
  tags: string[]
}>({ title: '', slug: '', difficulty: 'easy', visibility: 'private', tags: [] })

const tagNames = ref<string[]>([])
const newTag = ref('')

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await adminListProblems({
      q: filters.q.trim() || undefined,
      status: filters.status,
      visibility: filters.visibility,
      page: filters.page,
      page_size: filters.pageSize,
    })
    items.value = data.items
    total.value = data.total
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    loading.value = false
  }
}

function search() {
  filters.page = 1
  void load()
}

function openCreate() {
  form.title = ''
  form.slug = ''
  form.difficulty = 'easy'
  form.visibility = 'private'
  tagNames.value = []
  newTag.value = ''
  formError.value = ''
  dialogVisible.value = true
}

function addTag() {
  const name = newTag.value.trim()
  if (!name) return
  if (!tagNames.value.includes(name)) tagNames.value.push(name)
  newTag.value = ''
}

function removeTag(name: string) {
  tagNames.value = tagNames.value.filter((item) => item !== name)
}

async function submitCreate() {
  if (submitting.value) return
  formError.value = ''
  if (!form.title.trim()) {
    formError.value = '标题不能为空'
    return
  }
  if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(form.slug)) {
    formError.value = 'slug 须为 1-64 位小写字母/数字/连字符，且以字母或数字开头'
    return
  }
  submitting.value = true
  try {
    const csrf = await store.ensureCsrf()
    const created = await createProblem(
      {
        title: form.title.trim(),
        slug: form.slug.trim(),
        difficulty: form.difficulty,
        visibility: form.visibility,
        tags: tagNames.value,
      },
      csrf,
    )
    ElMessage.success('题目已创建（已生成 v1 草稿）')
    dialogVisible.value = false
    await router.push(`/admin/problems/${created.id}`)
  } catch (error) {
    formError.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
  } finally {
    submitting.value = false
  }
}

function onPageChange(page: number) {
  filters.page = page
  void load()
}

onMounted(load)
</script>

<template>
  <section class="admin-problems">
    <header class="head">
      <h2>题目管理</h2>
      <div class="head-actions">
        <el-button @click="importVisible = true">导入整题 ZIP</el-button>
        <el-button type="primary" @click="openCreate">新建题目</el-button>
      </div>
    </header>
    <ProblemImportDialog v-model="importVisible" />

    <div class="filters">
      <el-input
        v-model="filters.q"
        placeholder="搜索标题/编号"
        clearable
        class="search"
        @keyup.enter="search"
        @clear="search"
      />
      <el-select v-model="filters.status" placeholder="状态" clearable class="select">
        <el-option
          v-for="(label, value) in PROBLEM_STATUS_LABELS"
          :key="value"
          :label="label"
          :value="value"
        />
      </el-select>
      <el-select v-model="filters.visibility" placeholder="可见性" clearable class="select">
        <el-option label="公开" value="public" />
        <el-option label="私有" value="private" />
      </el-select>
      <el-button type="primary" @click="search">搜索</el-button>
    </div>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    >
      <el-button size="small" @click="load">重试</el-button>
    </el-alert>

    <el-table
      v-else
      v-loading="loading"
      :data="items"
      row-key="id"
      empty-text="暂无题目"
      class="table"
      @row-click="(row: AdminProblemDetail) => router.push(`/admin/problems/${row.id}`)"
    >
      <el-table-column prop="id" label="ID" width="80" />
      <el-table-column prop="slug" label="编号" width="160" />
      <el-table-column prop="title" label="标题" min-width="200" />
      <el-table-column label="难度" width="90">
        <template #default="{ row }">{{ DIFFICULTY_LABELS[row.difficulty as Difficulty] }}</template>
      </el-table-column>
      <el-table-column label="可见性" width="90">
        <template #default="{ row }">{{ row.visibility === 'public' ? '公开' : '私有' }}</template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag size="small" :type="row.status === 'published' ? 'success' : row.status === 'archived' ? 'danger' : 'info'">
            {{ PROBLEM_STATUS_LABELS[row.status as ProblemStatus] }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="版本" width="90">
        <template #default="{ row }">{{ row.versions_count }}</template>
      </el-table-column>
    </el-table>

    <div v-if="!errorMessage" class="pager">
      <el-pagination
        :current-page="filters.page"
        :page-size="filters.pageSize"
        :total="total"
        layout="total, prev, pager, next"
        @current-change="onPageChange"
      />
    </div>

    <el-dialog v-model="dialogVisible" title="新建题目" width="560px">
      <el-form label-width="88px" @submit.prevent>
        <el-form-item label="标题" required>
          <el-input v-model="form.title" maxlength="120" placeholder="例如：A+B 问题" />
        </el-form-item>
        <el-form-item label="slug" required>
          <el-input v-model="form.slug" maxlength="64" placeholder="例如：a-plus-b" />
        </el-form-item>
        <el-form-item label="难度">
          <el-select v-model="form.difficulty">
            <el-option
              v-for="(label, value) in DIFFICULTY_LABELS"
              :key="value"
              :label="label"
              :value="value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="可见性">
          <el-radio-group v-model="form.visibility">
            <el-radio value="private">私有</el-radio>
            <el-radio value="public">公开</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="标签">
          <div class="tags-editor">
            <el-tag
              v-for="name in tagNames"
              :key="name"
              closable
              class="tag-item"
              @close="removeTag(name)"
            >
              {{ name }}
            </el-tag>
            <div class="tag-add">
              <el-input
                v-model="newTag"
                size="small"
                placeholder="输入标签后回车"
                @keyup.enter="addTag"
              />
              <el-button size="small" @click="addTag">添加</el-button>
            </div>
          </div>
        </el-form-item>
      </el-form>
      <el-alert v-if="formError" type="error" :closable="false" :title="formError" />
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" :disabled="submitting" @click="submitCreate">创建</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.admin-problems {
  padding-top: 8px;
}

.head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.head-actions {
  display: flex;
  flex-wrap: wrap;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
}

.search {
  width: 220px;
}

.select {
  width: 130px;
}

.table {
  cursor: pointer;
}

.state {
  margin-bottom: 12px;
}

.pager {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}

.tags-editor {
  width: 100%;
}

.tag-item {
  margin: 0 6px 6px 0;
}

.tag-add {
  display: flex;
  gap: 8px;
  margin-top: 4px;
}
</style>
