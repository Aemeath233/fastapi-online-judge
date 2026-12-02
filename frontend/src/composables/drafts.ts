/** 本地草稿：键包含用户/题目/语言/上下文，隔离不同身份与语言（方案 §3.3）。 */

import { onBeforeUnmount, onMounted, ref, shallowRef, watch, type Ref } from 'vue'

export interface DraftKey {
  userId: string | null
  problemId: string
  language: string
  context: string
}

const DRAFT_VERSION = 'v2'
const EDITED_AT = 'oj:draft-edited:'

export function draftStorageKey(key: DraftKey): string {
  const user = key.userId ?? 'anon'
  return `oj:draft:${DRAFT_VERSION}:${user}:${key.problemId}:${key.language}:${key.context}`
}

export function loadDraft(key: DraftKey): string | null {
  try {
    return localStorage.getItem(draftStorageKey(key))
  } catch {
    return null
  }
}

export function saveDraft(key: DraftKey, source: string): boolean {
  const storageKey = draftStorageKey(key)
  try {
    if (localStorage.getItem(storageKey) !== source) localStorage.setItem(storageKey, source)
  } catch {
    return false
  }
  try {
    if (key.userId && key.context === 'practice' && hasUserSource(key.language, source)) {
      localStorage.setItem(EDITED_AT + storageKey, String(Date.now()))
    } else {
      localStorage.removeItem(EDITED_AT + storageKey)
    }
  } catch {
    // 索引写失败时源码仍已保存在主键。
  }
  return true
}

export interface RecentDraft {
  problemId: string
  language: string
  editedAt: number
}

function hasUserSource(language: string, source: string | null): boolean {
  return !!source?.trim() && source !== LANGUAGE_TEMPLATES[language]
}

export function recentPracticeDrafts(userId: string): RecentDraft[] {
  const prefix = `oj:draft:${DRAFT_VERSION}:${userId}:`
  const drafts = new Map<string, RecentDraft>()
  try {
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i)
      if (!key?.startsWith(prefix)) continue
      const [problemId, language, context] = key.slice(prefix.length).split(':')
      if (!/^[1-9][0-9]{0,18}$/.test(problemId) || !language || context !== 'practice') continue
      if (!hasUserSource(language, localStorage.getItem(key))) continue
      const editedAt = Number(localStorage.getItem(EDITED_AT + key)) || 0
      const previous = drafts.get(problemId)
      if (!previous || editedAt > previous.editedAt) {
        drafts.set(problemId, { problemId, language, editedAt })
      }
    }
  } catch {
    // 隐私模式可能不允许读浏览器存储。
  }
  return [...drafts.values()].sort((a, b) => b.editedAt - a.editedAt).slice(0, 20)
}

const LANGUAGE_PREF = 'oj:pref:language'

export function loadPreferredLanguage(userId: string | null): string | null {
  try {
    return localStorage.getItem(`${LANGUAGE_PREF}:${userId ?? 'anon'}`)
  } catch {
    return null
  }
}

export function savePreferredLanguage(userId: string | null, language: string): void {
  try {
    localStorage.setItem(`${LANGUAGE_PREF}:${userId ?? 'anon'}`, language)
  } catch {
    // 忽略
  }
}

export const LANGUAGE_TEMPLATES: Record<string, string> = {
  cpp17: `#include <iostream>

int main() {
    // 在此编写解法
    return 0;
}
`,
  python3: `import sys

def main() -> None:
    # 在此编写解法
    pass

if __name__ == "__main__":
    main()
`,
  java21: `public class Main {
    public static void main(String[] args) {
        // 在此编写解法
    }
}
`,
}

export function loadLegacyDraft(key: DraftKey, slug: string): string | null {
  const user = key.userId ?? 'anon'
  try {
    return localStorage.getItem(`oj:draft:v1:${user}:${slug}:${key.language}:${key.context}`)
  } catch {
    return null
  }
}

export function legacyPracticeDrafts(userId: string): { slug: string; language: string; source: string }[] {
  const prefix = `oj:draft:v1:${userId}:`
  try {
    return Object.keys(localStorage).filter((key) => key.startsWith(prefix)).flatMap((key) => {
      const [slug, language, context] = key.slice(prefix.length).split(':')
      const source = localStorage.getItem(key)
      return context === 'practice' && slug && language && source !== null ? [{ slug, language, source }] : []
    })
  } catch {
    return []
  }
}

let loginDraft: { key: DraftKey; source: string; until: number } | undefined

export function stageAnonymousDraft(key: DraftKey, source: string): void {
  loginDraft = key.userId === null && hasUserSource(key.language, source)
    ? { key: { ...key }, source, until: Date.now() + 300000 } : undefined
}

export function consumeAnonymousDraft(problemId: string, context: string) {
  const staged = loginDraft
  if (!staged || staged.until < Date.now()) {
    loginDraft = undefined
    return undefined
  }
  if (staged.key.problemId !== problemId || staged.key.context !== context) return undefined
  loginDraft = undefined
  return { language: staged.key.language, source: staged.source }
}

export function useProblemDraft(source: Ref<string>, getKey: () => DraftKey | null) {
  const draftError = ref('')
  const undoSource = shallowRef<string | null>(null)
  const recoverable = shallowRef<{ source: string; label: string } | null>(null)
  const temporary = new Map<string, string>()
  let pending: { key: DraftKey; source: string } | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let restoring = false

  function setSource(value: string): void {
    restoring = true
    source.value = value
    restoring = false
  }

  function clearTimer(): void {
    clearTimeout(timer)
    timer = undefined
  }

  function flushDraft(): void {
    clearTimer()
    if (!pending) return
    const edit = pending
    pending = null
    const key = draftStorageKey(edit.key)
    if (saveDraft(edit.key, edit.source)) {
      temporary.delete(key)
      draftError.value = ''
    } else {
      temporary.set(key, edit.source)
      draftError.value = '草稿保存失败，请在刷新前复制源码。'
    }
  }

  function saveWhenHidden(): void {
    if (document.hidden) flushDraft()
  }

  onMounted(() => {
    window.addEventListener('pagehide', flushDraft)
    document.addEventListener('visibilitychange', saveWhenHidden)
  })
  onBeforeUnmount(() => {
    window.removeEventListener('pagehide', flushDraft)
    document.removeEventListener('visibilitychange', saveWhenHidden)
    flushDraft()
  })

  watch(source, (value) => {
    const key = getKey()
    if (restoring || !key) return
    undoSource.value = null
    pending = { key, source: value }
    clearTimer()
    timer = setTimeout(flushDraft, 400)
  }, { flush: 'sync' })

  function loadSource(legacySlug: string, anonymousSource?: string, legacyContext?: string): void {
    flushDraft()
    undoSource.value = null
    recoverable.value = null
    const key = getKey()
    if (!key) {
      setSource('')
      draftError.value = ''
      return
    }
    const temporarySource = temporary.get(draftStorageKey(key))
    const draft = temporarySource ?? loadDraft(key)
    const template = LANGUAGE_TEMPLATES[key.language] ?? ''
    setSource(draft ?? template)
    draftError.value = temporarySource === undefined ? '' : '草稿保存失败，请在刷新前复制源码。'
    if (anonymousSource !== undefined) {
      if (draft === null) {
        setSource(anonymousSource)
        pending = { key, source: anonymousSource }
        flushDraft()
      } else if (draft !== anonymousSource) {
        recoverable.value = { source: anonymousSource, label: '登录前的草稿' }
      }
      return
    }
    if (draft === null) {
      const legacy = legacySlug && loadLegacyDraft({ ...key, context: legacyContext ?? key.context }, legacySlug)
      if (legacy) recoverable.value = { source: legacy, label: '旧草稿' }
    }
  }

  function restoreSource(value: string): void {
    const key = getKey()
    if (!key) return
    setSource(value)
    pending = { key, source: value }
    flushDraft()
  }

  function undoRestore(): void {
    const previous = undoSource.value
    if (previous === null) return
    undoSource.value = null
    restoreSource(previous)
  }

  function restoreCandidate(): void {
    const candidate = recoverable.value
    if (!candidate) return
    undoSource.value = source.value
    recoverable.value = null
    restoreSource(candidate.source)
  }

  return { draftError, undoSource, recoverable, flushDraft, loadSource, undoRestore, restoreCandidate }
}
