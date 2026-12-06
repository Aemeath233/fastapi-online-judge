<script setup lang="ts">
import { nextTick, ref, useId, useSlots, watch } from 'vue'

import OjIcon from '@/components/OjIcon.vue'
import { useSplitPane } from '@/composables/useSplitPane'

const props = defineProps<{ submissionId?: string }>()
const id = useId()
const slots = useSlots()
const panes = [
  { key: 'statement', label: '题面' },
  { key: 'editor', label: '作答' },
  { key: 'result', label: '结果' },
  { key: 'solutions', label: '题解' },
] as const
type Pane = (typeof panes)[number]['key']
const activePane = ref<Pane>('statement')
const visitedSolutions = ref(false)
const grid = ref<HTMLElement | null>(null)
const side = ref<HTMLElement | null>(null)
const readingHidden = ref(false)
const consoleOpen = ref(false)
const consolePane = ref<'trial' | 'result'>('result')
const { value: readingWidth, dragging: readingDrag, handlers: readingEvents } = useSplitPane(
  grid, 'horizontal', { min: 28, max: 68, initial: 46 }, 'oj:workspace-reading-width',
)
const { value: editorHeight, dragging: consoleDrag, handlers: consoleEvents } = useSplitPane(
  side, 'vertical', { min: 35, max: 76, initial: 65 }, 'oj:workspace-editor-height',
)
function showConsole(pane: 'trial' | 'result') {
  consolePane.value = pane
  consoleOpen.value = true
  if (window.matchMedia?.('(max-width: 819px)').matches) focusPane('result')
}
defineExpose({ showConsole })

function showPane(pane: Pane): void {
  if (pane === 'solutions') visitedSolutions.value = true
  activePane.value = pane
  if (pane === 'result') consoleOpen.value = true
}

function focusPane(pane: Pane): void {
  showPane(pane)
  void nextTick(() => {
    document.getElementById(`${id}-${pane}-control`)?.focus({ preventScroll: true })
  })
}

watch(() => props.submissionId, (submissionId) => {
  if (!submissionId) return
  consolePane.value = 'result'
  consoleOpen.value = true
  if (activePane.value === 'editor' && window.matchMedia?.('(max-width: 819px)').matches) focusPane('result')
}, { immediate: true })
</script>

<template>
  <div
    class="problem-workspace"
    :data-pane="activePane"
    :data-reading-hidden="readingHidden"
    :data-dragging="readingDrag || consoleDrag"
  >
    <div class="workspace-topline">
      <slot name="heading" />
      <button
        type="button"
        class="oj-button workspace-focus-toggle"
        :aria-controls="`${id}-reading`"
        :aria-expanded="!readingHidden"
        @click="readingHidden = !readingHidden"
      >
        <OjIcon :name="readingHidden ? 'panel-left-open' : 'panel-left-close'" :size="15" />
        <span>{{ readingHidden ? '展开题面' : '收起题面' }}</span>
      </button>
    </div>

    <div class="workspace-controls workspace-mobile-controls" role="group" aria-label="做题页面区域">
      <button
        v-for="pane in panes.filter((entry) => entry.key !== 'solutions' || slots.solutions)"
        :key="pane.key"
        :id="`${id}-${pane.key}-control`"
        type="button"
        :aria-pressed="activePane === pane.key"
        :aria-controls="`${id}-${pane.key}`"
        @click="showPane(pane.key)"
      >
        {{ pane.label }}
        <span v-if="pane.key === 'result' && submissionId" class="result-dot" aria-hidden="true" />
      </button>
    </div>

    <div ref="grid" class="workspace-grid" :style="{ '--reading-width': readingWidth + '%' }">
      <section :id="`${id}-reading`" class="workspace-reading" aria-label="题面与题解">
        <div v-if="slots.solutions" class="workspace-reading-controls" role="group" aria-label="阅读区域">
          <button type="button" :aria-pressed="activePane !== 'solutions'" :aria-controls="`${id}-statement`" @click="showPane('statement')">题面</button>
          <button type="button" :aria-pressed="activePane === 'solutions'" :aria-controls="`${id}-solutions`" @click="showPane('solutions')">题解</button>
        </div>
        <div v-show="activePane !== 'solutions'" :id="`${id}-statement`" class="workspace-reading-panel">
          <slot name="statement" />
        </div>
        <div v-if="slots.solutions" v-show="activePane === 'solutions'" :id="`${id}-solutions`" class="workspace-reading-panel">
          <slot v-if="visitedSolutions" name="solutions" :active="activePane === 'solutions'" />
        </div>
      </section>
      <div
        v-if="!readingHidden"
        class="workspace-resizer workspace-resizer--columns"
        role="separator"
        tabindex="0"
        aria-orientation="vertical"
        aria-label="调整题面宽度"
        :aria-controls="`${id}-reading`"
        :aria-valuenow="readingWidth"
        :aria-valuemin="28"
        :aria-valuemax="68"
        v-on="readingEvents"
      />
      <div
        ref="side"
        class="workspace-side"
        :data-console-open="consoleOpen"
        :style="{ '--editor-height': editorHeight + '%' }"
      >
        <section :id="`${id}-editor`" class="workspace-editor" aria-label="作答">
          <slot name="editor" />
        </section>
        <div
          v-if="consoleOpen"
          class="workspace-resizer workspace-resizer--rows"
          role="separator"
          tabindex="0"
          aria-orientation="horizontal"
          aria-label="调整控制台高度"
          :aria-controls="`${id}-editor`"
          :aria-valuenow="editorHeight"
          :aria-valuemin="35"
          :aria-valuemax="76"
          v-on="consoleEvents"
        />
        <section :id="`${id}-result`" class="workspace-result" aria-label="控制台">
          <div class="workspace-console-bar" role="group" aria-label="控制台内容">
            <button
              v-if="slots.trial"
              type="button"
              :aria-pressed="consoleOpen && consolePane === 'trial'"
              :aria-controls="`${id}-trial-console`"
              @click="showConsole('trial')"
            >
              <OjIcon name="terminal" :size="14" />
              <span>测试与运行</span>
            </button>
            <button
              type="button"
              :aria-pressed="consoleOpen && consolePane === 'result'"
              :aria-controls="`${id}-submission-console`"
              @click="showConsole('result')"
            >
              <OjIcon name="check-circle" :size="14" />
              <span>提交结果</span>
              <span v-if="submissionId" class="result-dot" aria-hidden="true" />
            </button>
            <button
              v-if="consoleOpen"
              type="button"
              class="workspace-console-collapse"
              aria-label="折叠控制台"
              @click="consoleOpen = false"
            >
              <OjIcon name="chevron-down" :size="14" />
              <span>折叠</span>
            </button>
          </div>
          <div class="workspace-console-scroll">
            <div v-if="slots.trial" v-show="consolePane === 'trial'" :id="`${id}-trial-console`">
              <slot name="trial" />
            </div>
            <div v-show="consolePane === 'result'" :id="`${id}-submission-console`">
              <slot v-if="submissionId" name="result" />
              <div v-else class="result-empty">
                <h2>评测结果</h2>
                <p>提交代码后在这里查看评测状态和结果。</p>
              </div>
            </div>
            <div class="workspace-continue">
              <button type="button" class="oj-button" @click="focusPane('editor')">继续作答</button>
            </div>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<style src="@/assets/problem-workspace.css"></style>
