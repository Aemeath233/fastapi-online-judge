import { computed, ref, watchEffect } from 'vue'

export type SiteTheme = 'system' | 'light' | 'dark'
const STORAGE_KEY = 'oj:theme'
function valid(value: string | null): SiteTheme {
  return value === 'light' || value === 'dark' ? value : 'system'
}
function current(): SiteTheme {
  try { return valid(window.localStorage.getItem(STORAGE_KEY)) } catch { return 'system' }
}
export const siteTheme = ref<SiteTheme>(current())
const media = typeof window !== 'undefined' ? window.matchMedia?.('(prefers-color-scheme: dark)') : undefined
const osDark = ref(media?.matches ?? false)
export const resolvedTheme = computed(() => siteTheme.value === 'system'
  ? (osDark.value ? 'dark' : 'light')
  : siteTheme.value)
media?.addEventListener?.('change', (event) => { osDark.value = event.matches })
if (typeof window !== 'undefined') {
  window.addEventListener('storage', (event) => {
    if (event.key === STORAGE_KEY) siteTheme.value = valid(event.newValue)
  })
}
watchEffect(() => {
  if (typeof document !== 'undefined') {
    document.documentElement.dataset.theme = resolvedTheme.value
    document.documentElement.classList.toggle('dark', resolvedTheme.value === 'dark')
  }
})
export function setTheme(next: SiteTheme) {
  siteTheme.value = valid(next)
  try { window.localStorage.setItem(STORAGE_KEY, siteTheme.value) } catch { /* Storage is optional. */ }
}
