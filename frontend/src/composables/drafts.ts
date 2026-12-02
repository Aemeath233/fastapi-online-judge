/** 本地草稿：键包含用户/题目/语言/上下文，隔离不同身份与语言（方案 §3.3）。 */

import { ref, shallowRef, watch, type Ref } from 'vue'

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

export function clearDraft(key: DraftKey): boolean {
  const storageKey = draftStorageKey(key)
  try {
    localStorage.removeItem(storageKey)
  } catch {
    return false
  }
  try {
    localStorage.removeItem(EDITED_AT + storageKey)
  } catch {
    // 继续做题只读取存在的源码键。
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
  const draftHint = ref('')
  const confirmingClear = ref(false)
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
      draftHint.value = '草稿已自动保存到本机'
    } else {
      temporary.set(key, edit.source)
      draftHint.value = '草稿保存失败，请在刷新前复制源码。'
    }
  }

  watch(source, (value) => {
    const key = getKey()
    if (restoring || !key) return
    confirmingClear.value = false
    undoSource.value = null
    pending = { key, source: value }
    clearTimer()
    timer = setTimeout(flushDraft, 400)
  }, { flush: 'sync' })

  function loadSource(legacySlug: string, anonymousSource?: string, legacyContext?: string): void {
    flushDraft()
    confirmingClear.value = false
    undoSource.value = null
    recoverable.value = null
    const key = getKey()
    if (!key) {
      setSource('')
      draftHint.value = ''
      return
    }
    const temporarySource = temporary.get(draftStorageKey(key))
    const draft = temporarySource ?? loadDraft(key)
    const template = LANGUAGE_TEMPLATES[key.language] ?? ''
    setSource(draft ?? template)
    draftHint.value = temporarySource !== undefined
      ? '草稿保存失败，请在刷新前复制源码。'
      : draft !== null ? '已恢复本地草稿' : ''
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
      if (legacy) recoverable.value = { source: legacy, label: '按旧题号保存的草稿' }
    }
  }

  function clearLocalDraft(): void {
    const key = getKey()
    if (!key) return
    confirmingClear.value = false
    if (!clearDraft(key)) {
      draftHint.value = '无法清空本机草稿，当前源码已保留。'
      return
    }
    clearTimer()
    pending = null
    temporary.delete(draftStorageKey(key))
    undoSource.value = source.value
    setSource(LANGUAGE_TEMPLATES[key.language] ?? '')
    draftHint.value = '草稿已清空'
  }

  function restoreSource(value: string): void {
    const key = getKey()
    if (!key) return
    setSource(value)
    pending = { key, source: value }
    flushDraft()
  }

  function undoClear(): void {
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

  return { draftHint, confirmingClear, undoSource, recoverable, flushDraft, loadSource, clearLocalDraft, undoClear, restoreCandidate }
}
