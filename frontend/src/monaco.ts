/** Monaco 单例与 worker 配置（仅内置语言高亮，不启用语言服务）。 */

import * as monaco from 'monaco-editor'
import editorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker'

interface MonacoEnvironmentLike {
  getWorker: (_moduleId: string, _label: string) => Worker
}

;(self as unknown as { MonacoEnvironment: MonacoEnvironmentLike }).MonacoEnvironment = {
  getWorker: () => new editorWorker(),
}

export { monaco }

export function languageId(key: string): string {
  return key === 'python3' ? 'python' : 'cpp'
}
