<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { languageId, monaco } from '@/monaco'

const props = withDefaults(
  defineProps<{
    modelValue: string
    language: string
    height?: number
    readonly?: boolean
  }>(),
  { height: 420, readonly: false },
)
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const container = ref<HTMLElement | null>(null)
let editor: monaco.editor.IStandaloneCodeEditor | null = null
let applyingModelValue = false

onMounted(() => {
  if (!container.value) return
  editor = monaco.editor.create(container.value, {
    value: props.modelValue,
    language: languageId(props.language),
    theme: 'oj-editor',
    ariaLabel: '代码编辑器',
    automaticLayout: true,
    minimap: { enabled: false },
    fontSize: 14,
    fontFamily: "'Geist Mono', Consolas, monospace",
    lineHeight: 22,
    padding: { top: 12, bottom: 12 },
    lineNumbersMinChars: 3,
    tabSize: 4,
    scrollBeyondLastLine: false,
    readOnly: props.readonly,
    wordWrap: 'on',
  })
  editor.onDidChangeModelContent(() => {
    if (editor && !applyingModelValue) emit('update:modelValue', editor.getValue())
  })
})

watch(
  () => props.modelValue,
  (value) => {
    if (editor && editor.getValue() !== value) {
      const position = editor.getPosition()
      applyingModelValue = true
      try {
        editor.setValue(value)
      } finally {
        applyingModelValue = false
      }
      if (position) editor.setPosition(position)
    }
  },
)

watch(
  () => props.language,
  (value) => {
    const model = editor?.getModel()
    if (model && editor) monaco.editor.setModelLanguage(model, languageId(value))
  },
)

onBeforeUnmount(() => {
  editor?.dispose()
  editor = null
})
</script>

<template>
  <div ref="container" class="code-editor" :style="{ height: `${height}px` }" />
</template>

<style scoped>
.code-editor {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid var(--line);
  border-radius: 6px;
  overflow: hidden;
}

@media (max-width: 819px) {
  .code-editor {
    max-height: 55dvh;
    min-height: 216px;
  }
}
</style>
