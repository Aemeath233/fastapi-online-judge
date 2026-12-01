/** Monaco 单例与 worker 配置（仅内置语言高亮，不启用语言服务）。 */

import * as monaco from 'monaco-editor'
import editorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker'

interface MonacoEnvironmentLike {
  getWorker: (_moduleId: string, _label: string) => Worker
}

;(self as unknown as { MonacoEnvironment: MonacoEnvironmentLike }).MonacoEnvironment = {
  getWorker: () => new editorWorker(),
}

monaco.editor.defineTheme('oj-editor', {
  base: 'vs-dark',
  inherit: true,
  rules: [],
  colors: {
    'editor.background': '#172b27',
    'editor.foreground': '#e4efe8',
    'editor.lineHighlightBackground': '#233b35',
    'editorLineNumber.foreground': '#92afa4',
    'editorLineNumber.activeForeground': '#e4efe8',
    'editorIndentGuide.background1': '#325048',
    'editor.selectionBackground': '#365a50',
    'editorCursor.foreground': '#d4ead0',
  },
})

export { monaco }

export function languageId(key: string): string {
  if (key === 'java21') return 'java'
  return key === 'python3' ? 'python' : 'cpp'
}
