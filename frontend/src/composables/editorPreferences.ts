import { shallowRef } from 'vue'

interface Preferences {
  fontSize: number
  tabSize: number
  wrap: boolean
  theme: string
}
const key = 'oj:editor-preferences'
function normalize(raw: Partial<Preferences> | null): Preferences {
  return {
    fontSize: raw?.fontSize === 13 || raw?.fontSize === 16 ? raw.fontSize : 14,
    tabSize: raw?.tabSize === 2 ? 2 : 4,
    wrap: raw?.wrap !== false,
    theme: raw?.theme === 'dark' || raw?.theme === 'light' ? raw.theme : 'site',
  }
}
function initial(): Preferences {
  try { return normalize(JSON.parse(localStorage.getItem(key) || 'null')) } catch { return normalize(null) }
}
export const editorPreferences = shallowRef(initial())
export function updateEditorPreferences(changes: Partial<Preferences>): void {
  editorPreferences.value = normalize({ ...editorPreferences.value, ...changes })
  try { localStorage.setItem(key, JSON.stringify(editorPreferences.value)) } catch { /* Storage optional. */ }
}
