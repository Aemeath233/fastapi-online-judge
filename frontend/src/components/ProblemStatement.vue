<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed } from 'vue'

import { renderProblemStatement, renderSolutionMarkdown } from '@/api/markdown'
import type { ProblemDetail } from '@/api/problems'

const props = defineProps<{
  markdown: string
  samples: ProblemDetail['samples']
  attachmentBase?: string
  attachmentUrl?: (name: string) => string | undefined
}>()
const body = computed(() => renderProblemStatement(props.markdown, (filename) =>
  props.attachmentUrl ? props.attachmentUrl(filename) :
    props.attachmentBase ? `${props.attachmentBase}/${encodeURIComponent(filename)}` : undefined,
).map((block) => {
  if ('html' in block) return block
  const legacy = block.sampleOrdinal === null
  return { legacy, samples: legacy ? props.samples : props.samples.filter(({ ordinal }) => ordinal === block.sampleOrdinal) }
}))

async function copy(text: string, label: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success(`${label}已复制`)
  } catch {
    ElMessage.warning('复制失败，请手动选择文本')
  }
}
</script>

<template>
  <div class="problem-statement">
    <template v-for="(block, index) in body" :key="index">
      <div v-if="'html' in block" v-show="block.html" class="markdown" v-html="block.html" />
      <section v-else-if="block.samples.length" class="sample-section" aria-label="样例">
        <h2 v-if="block.legacy">样例</h2>
        <el-card v-for="sample in block.samples" :key="sample.ordinal" class="sample" shadow="never">
          <div class="sample-head">
            <strong>样例 {{ sample.ordinal }}</strong>
            <div class="sample-actions">
              <el-button size="small" @click="copy(sample.input, '输入')">复制输入</el-button>
              <el-button size="small" @click="copy(sample.output, '输出')">复制输出</el-button>
            </div>
          </div>
          <div class="sample-body">
            <div><p class="caption">输入</p><pre>{{ sample.input }}</pre></div>
            <div><p class="caption">输出</p><pre>{{ sample.output }}</pre></div>
          </div>
          <div v-if="sample.explanation" class="markdown explanation" v-html="renderSolutionMarkdown(sample.explanation)" />
        </el-card>
      </section>
    </template>
  </div>
</template>

<style scoped>
.problem-statement { min-width: 0; }
.markdown { max-width: 68ch; overflow-wrap: anywhere; line-height: 1.78; }
.markdown :deep(:is(h1, h2, h3)) { margin: 1.15em 0 0.45em; line-height: 1.35; }
.markdown :deep(h1) { font-size: 1.25rem; }
.markdown :deep(h2) { font-size: 1.08rem; }
.markdown :deep(h3) { font-size: 1rem; }
.markdown :deep(p) { margin: 8px 0; }
.markdown :deep(img) { max-width: 100%; height: auto; vertical-align: middle; }
.markdown :deep(:is(ol, ul)) { margin-block: 8px; padding-inline-start: 1.5em; }
.markdown :deep(li + li) { margin-top: 3px; }
.markdown :deep(blockquote) {
  margin: 12px 0; padding: 4px 14px; border-inline-start: 3px solid var(--line);
  background: var(--subtle); color: var(--muted);
}
.markdown :deep(.markdown-table) { max-width: 100%; overflow-x: auto; margin-block: 12px; }
.markdown :deep(table) { border-collapse: collapse; min-width: 100%; overflow-wrap: normal; }
.markdown :deep(:is(th, td)) { min-width: 6ch; padding: 6px 10px; border: 1px solid var(--line); }
.markdown :deep(th) { background: var(--subtle); text-align: start; }
.markdown :deep(:not(pre) > code) { border-radius: 4px; background: var(--subtle); padding: 0.1em 0.3em; }
.markdown :deep(.katex-display) { overflow-x: auto; overflow-y: hidden; padding-block: 0.15em; }
.markdown :deep(pre), .sample-body pre {
  max-width: 100%; margin: 0; padding: 10px; overflow: auto;
  border-radius: 6px; background: var(--subtle); font-family: var(--mono);
}
.sample-section { margin-block: 18px; }
.sample-section:last-child { margin-bottom: 0; }
.sample-section h2 { margin: 0; font-size: 1.08rem; }
.sample { margin-top: 10px; --el-card-padding: 12px; --el-card-border-color: var(--line); }
.sample-head, .sample-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.sample-head { justify-content: space-between; font-size: 0.875rem; }
.sample-actions :deep(.el-button + .el-button) { margin-left: 0; }
.sample-body { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-top: 10px; }
.sample-body pre { min-height: 20px; }
.caption, .explanation { margin: 6px 0; color: var(--muted); font-size: 0.8125rem; }
@media (max-width: 480px) {
  .sample-body { grid-template-columns: minmax(0, 1fr); }
}
</style>
