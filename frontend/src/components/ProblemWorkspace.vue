<script setup lang="ts">
import { nextTick, ref, useId, watch } from 'vue'

const props = defineProps<{ submissionId?: string }>()
const id = useId()
const panes = [
  { key: 'statement', label: '题面' },
  { key: 'editor', label: '作答' },
  { key: 'result', label: '结果' },
] as const
type Pane = (typeof panes)[number]['key']
const activePane = ref<Pane>('statement')

function focusPane(pane: Pane): void {
  activePane.value = pane
  void nextTick(() => {
    document.getElementById(`${id}-${pane}-control`)?.focus({ preventScroll: true })
  })
}

watch(() => props.submissionId, (submissionId) => {
  if (
    submissionId &&
    activePane.value === 'editor' &&
    window.matchMedia?.('(max-width: 819px)').matches
  ) {
    focusPane('result')
  }
})
</script>

<template>
  <div class="problem-workspace" :data-pane="activePane">
    <slot name="heading" />

    <div class="workspace-controls" role="group" aria-label="做题页面区域">
      <button
        v-for="pane in panes"
        :key="pane.key"
        :id="`${id}-${pane.key}-control`"
        type="button"
        :aria-pressed="activePane === pane.key"
        :aria-controls="`${id}-${pane.key}`"
        @click="activePane = pane.key"
      >
        {{ pane.label }}
        <span v-if="pane.key === 'result' && submissionId" class="result-dot" aria-hidden="true" />
      </button>
    </div>

    <div class="workspace-grid">
      <section :id="`${id}-statement`" class="workspace-reading" aria-label="题面">
        <slot name="statement" />
      </section>
      <div class="workspace-side">
        <section :id="`${id}-editor`" class="workspace-editor" aria-label="作答">
          <slot name="editor" />
        </section>
        <section :id="`${id}-result`" class="workspace-result" aria-label="评测结果">
          <slot v-if="submissionId" name="result" />
          <div v-else class="result-empty">
            <h2>评测结果</h2>
            <p>提交代码后在这里查看评测状态和结果。</p>
          </div>
          <div v-if="submissionId" class="workspace-continue">
            <button type="button" class="oj-button" @click="focusPane('editor')">继续作答</button>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<style src="@/assets/problem-workspace.css"></style>
