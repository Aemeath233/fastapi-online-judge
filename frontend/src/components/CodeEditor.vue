<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { languageId, monaco } from '@/monaco'
import { LANGUAGE_TEMPLATES } from '@/composables/drafts'
import { editorPreferences, updateEditorPreferences } from '@/composables/editorPreferences'
import { resolvedTheme } from '@/composables/theme'

function applyEditorPreferences(): void {
  const settings = editorPreferences.value
  monaco.editor.setTheme(
    (settings.theme === 'site' ? resolvedTheme.value : settings.theme) === 'dark' ? 'oj-editor' : 'oj-editor-light',
  )
  editor?.updateOptions({ fontSize: settings.fontSize, wordWrap: settings.wrap ? 'on' : 'off' })
  editor?.getModel()?.updateOptions({ tabSize: settings.tabSize, insertSpaces: true })
}

function resetTemplate() {
  const defaultSource = LANGUAGE_TEMPLATES[props.language]
  if (!editor || !defaultSource || defaultSource === editor.getValue()) return
  if (!window.confirm('用当前语言的模板替换编辑器代码？可在编辑器中撤销。')) return
  const model = editor.getModel()
  if (!model) return
  editor.pushUndoStop()
  editor.executeEdits('oj-reset-template', [{ range: model.getFullModelRange(), text: defaultSource }])
  editor.pushUndoStop()
}


const props = withDefaults(
  defineProps<{
    modelValue: string
    language: string
    height?: number
    readonly?: boolean
    onRun?: () => void
    onSubmit?: () => void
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
  if (!props.readonly && props.onRun) {
    editor.addAction({
      id: 'oj-run-sample', label: '运行代码',
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter],
      run: () => { props.onRun?.() },
    })
  }
  if (!props.readonly && props.onSubmit) {
    editor.addAction({
      id: 'oj-submit-code', label: '提交代码',
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyMod.Shift | monaco.KeyCode.Enter],
      run: () => { props.onSubmit?.() },
    })
  }
  applyEditorPreferences()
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

watch([editorPreferences, resolvedTheme], applyEditorPreferences)

onBeforeUnmount(() => {
  editor?.dispose()
  editor = null
})
</script>

<template>
  <div class="code-editor">
    <details v-if="!readonly" class="editor-settings">
      <summary>编辑器设置</summary>
      <div class="editor-settings-options">
        <label>字号
          <select :value="editorPreferences.fontSize"
            @change="updateEditorPreferences({ fontSize: Number(($event.target as HTMLSelectElement).value) })">
            <option v-for="size in [13, 14, 16]" :key="size" :value="size">{{ size }} px</option>
          </select>
        </label>
        <label>缩进
          <select :value="editorPreferences.tabSize"
            @change="updateEditorPreferences({ tabSize: Number(($event.target as HTMLSelectElement).value) })">
            <option :value="2">2 空格</option><option :value="4">4 空格</option>
          </select>
        </label>
        <label>配色
          <select :value="editorPreferences.theme"
            @change="updateEditorPreferences({ theme: ($event.target as HTMLSelectElement).value })">
            <option value="site">跟随页面</option><option value="light">浅色</option><option value="dark">深色</option>
          </select>
        </label>
        <label><input type="checkbox" :checked="editorPreferences.wrap"
          @change="updateEditorPreferences({ wrap: ($event.target as HTMLInputElement).checked })" /> 自动换行</label>
        <button type="button" class="oj-button" :disabled="!LANGUAGE_TEMPLATES[language]" @click="resetTemplate">
          恢复语言模板
        </button>
      </div>
    </details>
    <div ref="container" class="code-editor-canvas" :style="{ height: `${height}px` }" />
  </div>
</template>

<style scoped>
.code-editor {
  display: flex;
  flex-direction: column;
  width: 100%;
  box-sizing: border-box;
  border: 1px solid var(--line);
  border-radius: 6px;
  overflow: hidden;
}

.editor-settings {
  background: var(--surface);
  color: var(--muted);
  padding: 4px 14px;
  font-size: .8rem;
}
.editor-settings summary { width: fit-content; cursor: pointer; }
.editor-settings-options { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; padding: 6px 0; }
.editor-settings-options select { color: var(--ink); background: var(--surface); border: 1px solid var(--line); }
.editor-settings-options button { min-height: 30px; cursor: pointer; }
.code-editor-canvas { flex: 1 0 auto; min-height: 0; }
@media (max-width: 819px) {
  .code-editor-canvas {
    max-height: 55dvh;
    min-height: 216px;
  }
}
</style>
