<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { ApiError } from '@/api/http'
import { renderMarkdown } from '@/api/markdown'
import {
  DIFFICULTY_LABELS,
  LANGUAGE_LABELS,
  getProblem,
  type ProblemDetail,
} from '@/api/problems'

const route = useRoute()
const loading = ref(false)
const errorMessage = ref('')
const notFound = ref(false)
const problem = ref<ProblemDetail | null>(null)

const statementHtml = computed(() => renderMarkdown(problem.value?.statement_md))
const inputSpecHtml = computed(() => renderMarkdown(problem.value?.input_spec_md))
const outputSpecHtml = computed(() => renderMarkdown(problem.value?.output_spec_md))
const hintHtml = computed(() => renderMarkdown(problem.value?.hint_md))

function limitRows(p: ProblemDetail) {
  return [
    { label: 'CPU 时间', value: `${p.limits.cpu_ms} ms` },
    { label: '总耗时', value: `${p.limits.wall_ms} ms` },
    { label: '内存', value: `${Math.round(p.limits.memory_bytes / 1024 / 1024)} MiB` },
    { label: '输出上限', value: `${Math.round(p.limits.output_bytes / 1024)} KiB` },
  ]
}

async function copy(text: string, label: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success(`${label}已复制`)
  } catch {
    ElMessage.warning('复制失败，请手动选择文本')
  }
}

async function load(slug: string) {
  loading.value = true
  errorMessage.value = ''
  notFound.value = false
  problem.value = null
  try {
    problem.value = await getProblem(slug)
  } catch (error) {
    if (error instanceof ApiError && error.code === 'PROBLEM_NOT_PUBLISHED') {
      notFound.value = true
    } else {
      errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
    }
  } finally {
    loading.value = false
  }
}

watch(
  () => route.params.slug,
  (slug) => {
    if (typeof slug === 'string' && slug) void load(slug)
  },
  { immediate: true },
)
</script>

<template>
  <section v-loading="loading" class="detail">
    <el-result
      v-if="notFound"
      icon="warning"
      title="题目不存在或未发布"
      sub-title="该题目可能已归档，或尚未公开。"
    >
      <template #extra>
        <router-link to="/problems"><el-button type="primary">返回题库</el-button></router-link>
      </template>
    </el-result>

    <el-alert
      v-else-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="state"
    >
      <el-button size="small" @click="load(String(route.params.slug))">重试</el-button>
    </el-alert>

    <article v-else-if="problem">
      <header class="head">
        <h2>{{ problem.title }}</h2>
        <div class="meta">
          <el-tag
            size="small"
            :type="problem.difficulty === 'easy' ? 'success' : problem.difficulty === 'hard' ? 'danger' : 'warning'"
          >
            {{ DIFFICULTY_LABELS[problem.difficulty] }}
          </el-tag>
          <el-tag v-for="tag in problem.tags" :key="tag.id" size="small" type="info">
            {{ tag.name }}
          </el-tag>
        </div>
        <p class="limits">
          <span v-for="row in limitRows(problem)" :key="row.label" class="limit">
            {{ row.label }}：{{ row.value }}
          </span>
        </p>
        <p class="languages">
          支持语言：
          <el-tag
            v-for="lang in problem.allowed_languages"
            :key="lang"
            size="small"
            effect="plain"
          >
            {{ LANGUAGE_LABELS[lang] ?? lang }}
          </el-tag>
        </p>
      </header>

      <section class="block">
        <h3>题目描述</h3>
        <div class="markdown" v-html="statementHtml" />
      </section>
      <section class="block">
        <h3>输入格式</h3>
        <div class="markdown" v-html="inputSpecHtml" />
      </section>
      <section class="block">
        <h3>输出格式</h3>
        <div class="markdown" v-html="outputSpecHtml" />
      </section>

      <section v-if="problem.samples.length" class="block">
        <h3>样例</h3>
        <el-card v-for="sample in problem.samples" :key="sample.ordinal" class="sample" shadow="never">
          <div class="sample-head">
            <strong>样例 {{ sample.ordinal }}</strong>
            <div class="sample-actions">
              <el-button size="small" @click="copy(sample.input, '输入')">复制输入</el-button>
              <el-button size="small" @click="copy(sample.output, '输出')">复制输出</el-button>
            </div>
          </div>
          <div class="sample-body">
            <div>
              <p class="caption">输入</p>
              <pre>{{ sample.input }}</pre>
            </div>
            <div>
              <p class="caption">输出</p>
              <pre>{{ sample.output }}</pre>
            </div>
          </div>
          <p v-if="sample.explanation" class="explanation">
            说明：{{ sample.explanation }}
          </p>
        </el-card>
      </section>

      <section v-if="problem.hint_md" class="block">
        <h3>提示</h3>
        <div class="markdown" v-html="hintHtml" />
      </section>
    </article>
  </section>
</template>

<style scoped>
.detail {
  min-height: 240px;
}

.head h2 {
  margin: 0 0 8px;
}

.meta {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.limits,
.languages {
  margin: 10px 0 0;
  font-size: 13px;
  color: #4e5969;
}

.limit {
  margin-right: 16px;
}

.block {
  margin-top: 24px;
  background: #fff;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  padding: 16px 20px;
}

.block h3 {
  margin: 0 0 12px;
  font-size: 16px;
}

.markdown :deep(h1),
.markdown :deep(h2),
.markdown :deep(h3) {
  font-size: 16px;
}

.markdown :deep(p) {
  line-height: 1.8;
  margin: 8px 0;
}

.markdown :deep(pre) {
  background: #f6f7f9;
  padding: 12px;
  border-radius: 6px;
  overflow: auto;
}

.sample {
  margin-bottom: 12px;
}

.sample-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.sample-body {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-top: 8px;
}

.sample-body pre {
  margin: 0;
  background: #f6f7f9;
  padding: 10px;
  border-radius: 6px;
  min-height: 48px;
  white-space: pre-wrap;
  word-break: break-all;
}

.caption {
  margin: 0 0 6px;
  font-size: 13px;
  color: #4e5969;
}

.explanation {
  margin: 10px 0 0;
  font-size: 13px;
  color: #4e5969;
}

.state {
  margin-bottom: 12px;
}
</style>
