/** 本地草稿：键包含用户/题目/语言/上下文，隔离不同身份与语言（方案 §3.3）。 */

import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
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


const handoffKey = (problemId: string, context: string) => `oj:draft-login:${problemId}:${context}`
interface LoginDraft {
  key: DraftKey
  source: string
  ownerId?: string
}
let loginDraft: LoginDraft | undefined

export function stageAnonymousDraft(key: DraftKey, source: string): void {
  if (key.userId !== null || !hasUserSource(key.language, source)) return
  loginDraft = { key: { ...key }, source }
  try {
    sessionStorage.setItem(handoffKey(key.problemId, key.context), JSON.stringify(loginDraft))
  } catch {
    // 浏览器拒绝存储时，同页跳转仍可使用内存副本。
  }
}

export function claimAnonymousDraft(userId: string, problemId: string, context: string) {
  const key = handoffKey(problemId, context)
  let staged = loginDraft?.key.problemId === problemId && loginDraft.key.context === context
    ? loginDraft
    : undefined
  try {
    if (!staged) {
      const saved = sessionStorage.getItem(key)
      if (saved) staged = JSON.parse(saved) as LoginDraft
    }
  } catch {
    // 仍可接续本页草稿。
  }
  if (!staged || staged.key?.problemId !== problemId || staged.key.context !== context ||
    staged.key.userId !== null || typeof staged.key.language !== 'string' ||
    typeof staged.source !== 'string' ||
    (staged.ownerId !== undefined && staged.ownerId !== userId)) return undefined

  if (loadDraft({ ...staged.key, userId }) === staged.source) {
    if (loginDraft === staged) loginDraft = undefined
    try { sessionStorage.removeItem(key) } catch { /* identical to the saved draft */ }
    return undefined
  }
  if (staged.ownerId === undefined) {
    loginDraft = staged = { ...staged, ownerId: userId }
    try {
      sessionStorage.setItem(key, JSON.stringify(staged))
    } catch {
      // 只保留已经绑定账号的内存副本，避免下次阅读时将旧的未绑定副本交给其他账号。
      try { sessionStorage.removeItem(key) } catch { /* browser storage is unavailable */ }
    }
  }
  return { language: staged.key.language, source: staged.source }
}

interface DraftEdit {
  key: DraftKey
  source: string
  base: string | null
}

const RECOVERY_PREFIX = 'oj:draft-recovery:'
const SAVE_FAILED = '草稿保存失败，离开前请复制源码。'
const CONFLICT = '其他标签页保存了不同的代码。'

function serializeDraftWrite(key: string, commit: () => void): Promise<void> | undefined {
  if (navigator.locks) return navigator.locks.request(key, commit)
  if (!window.indexedDB) return undefined

  // A readwrite transaction on one object store serializes localStorage commits
  // across tabs where Web Locks is unavailable. IndexedDB holds no source code.
  return new Promise((resolve, reject) => {
    const request = window.indexedDB.open('oj-draft-lock', 1)
    request.onupgradeneeded = () => { request.result.createObjectStore('locks') }
    request.onerror = () => reject(request.error)
    request.onsuccess = () => {
      const db = request.result
      const transaction = db.transaction('locks', 'readwrite')
      transaction.oncomplete = () => { db.close(); resolve() }
      transaction.onabort = () => { db.close(); reject(transaction.error) }
      transaction.objectStore('locks').get(key).onsuccess = commit
    }
  })
}

export function useProblemDraft(source: Ref<string>, getKey: () => DraftKey | null) {
  const draftError = ref('')
  const conflict = ref(false)
  const undoSource = shallowRef<string | null>(null)
  const recoverable = shallowRef<{ source: string; label: string } | null>(null)
  const tab = typeof crypto.randomUUID === 'function' ? crypto.randomUUID() : String(Math.random())
  interface RecoveryEntry {
    edit: DraftEdit
    journal: string
    raw: string
    durable: boolean
    recovered?: { journal: string; raw: string }
  }

  const edits = new Map<string, RecoveryEntry>()
  let activeKey = ''
  let base: string | null = null
  let pending: DraftEdit | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let restoring = false
  let journalSequence = 0

  function setSource(value: string): void {
    restoring = true
    source.value = value
    restoring = false
  }

  function setStatus(key: string, failure: string): void {
    if (key !== activeKey) return
    conflict.value = failure.startsWith(CONFLICT)
    draftError.value = failure
  }

  function dropJournal(entry: { journal: string; raw: string }): void {
    try {
      if (localStorage.getItem(entry.journal) === entry.raw) localStorage.removeItem(entry.journal)
    } catch {
      // 已提交的副本会在下次恢复时与主稿去重。
    }
  }

  function flushDraft(): void {
    clearTimeout(timer)
    if (!pending) return
    const edit = pending
    pending = null
    const key = draftStorageKey(edit.key)
    const previous = edits.get(key)
    const tabPrefix = `${RECOVERY_PREFIX}${key}:${tab}:`
    const journal = tabPrefix + ++journalSequence
    const entry: RecoveryEntry = { edit, durable: false, journal, raw: JSON.stringify(edit) }
    const oldCopy = previous?.durable ? previous : previous?.recovered
    entry.recovered = oldCopy && { journal: oldCopy.journal, raw: oldCopy.raw }
    edits.set(key, entry)
    try {
      localStorage.setItem(journal, entry.raw)
      entry.durable = true
      if (entry.recovered?.journal.startsWith(tabPrefix)) {
        dropJournal(entry.recovered)
        entry.recovered = undefined
      }
    } catch {
      setStatus(key, SAVE_FAILED)
    }

    function commit(): void {
      if (edits.get(key) !== entry) return
      try {
        const saved = localStorage.getItem(key)
        if (saved !== edit.base && saved !== edit.source) {
          setStatus(key, entry.durable ? CONFLICT : `${CONFLICT}${SAVE_FAILED}`)
          return
        }
        if (saved !== edit.source && !saveDraft(edit.key, edit.source)) {
          setStatus(key, SAVE_FAILED)
          return
        }
        if (key === activeKey) {
          base = edit.source
          if (pending && draftStorageKey(pending.key) === key && pending.base === edit.base) {
            pending.base = base
          }
        }
        edits.delete(key)
        dropJournal(entry)
        if (entry.recovered) dropJournal(entry.recovered)
        setStatus(key, '')
      } catch {
        setStatus(key, SAVE_FAILED)
      }
    }

    // 浏览器锁把跨标签的读、比对、写放在同一个临界区。
    // 下次打开可从独立副本恢复关闭页面时尚未完成的保存。
    function keepRecovery(): void {
      if (edits.get(key) !== entry) return
      // Without a cross-tab lock, a durable recovery copy is the only write.
      if (!entry.durable) return setStatus(key, SAVE_FAILED)
      const saved = loadDraft(edit.key)
      if (saved !== edit.base && saved !== edit.source) setStatus(key, CONFLICT)
    }
    try {
      const write = serializeDraftWrite(key, commit)
      if (write) void write.catch(keepRecovery)
      else keepRecovery()
    } catch {
      keepRecovery()
    }
  }

  function saveWhenHidden(): void {
    if (document.hidden) flushDraft()
  }

  function hasVolatileEdits(): boolean {
    return [...edits.values()].some((entry) => !entry.durable)
  }

  function guardUnload(event: BeforeUnloadEvent): void {
    flushDraft()
    if (!hasVolatileEdits()) return
    event.preventDefault()
    event.returnValue = ''
  }

  function mayLeave(): boolean {
    flushDraft()
    return !hasVolatileEdits() || window.confirm(SAVE_FAILED + ' 仍要离开吗？')
  }

  onBeforeRouteLeave(mayLeave)
  onBeforeRouteUpdate(mayLeave)

  function onStorage(event: StorageEvent): void {
    if (event.key !== activeKey || !activeKey) return
    if (pending || edits.has(activeKey)) {
      flushDraft()
      return
    }
    const key = getKey()
    if (!key || draftStorageKey(key) !== activeKey) return
    base = loadDraft(key)
    setSource(base ?? LANGUAGE_TEMPLATES[key.language] ?? '')
  }

  onMounted(() => {
    window.addEventListener('pagehide', flushDraft)
    window.addEventListener('beforeunload', guardUnload)
    window.addEventListener('storage', onStorage)
    document.addEventListener('visibilitychange', saveWhenHidden)
  })
  onBeforeUnmount(() => {
    window.removeEventListener('pagehide', flushDraft)
    window.removeEventListener('beforeunload', guardUnload)
    window.removeEventListener('storage', onStorage)
    document.removeEventListener('visibilitychange', saveWhenHidden)
    flushDraft()
  })

  watch(source, (value) => {
    const key = getKey()
    if (restoring || !key || draftStorageKey(key) !== activeKey) return
    undoSource.value = null
    pending = { key, source: value, base }
    clearTimeout(timer)
    timer = setTimeout(flushDraft, 400)
  }, { flush: 'sync' })

  function findRecovery(key: string, saved: string | null): RecoveryEntry | undefined {
    const prefix = RECOVERY_PREFIX + key + ':'
    let journals: string[]
    try {
      journals = Object.keys(localStorage).filter((item) => item.startsWith(prefix))
    } catch {
      return undefined
    }
    for (const journal of journals) {
      try {
        const raw = localStorage.getItem(journal)
        if (!raw) continue
        const edit = JSON.parse(raw) as DraftEdit | null
        if (!edit?.key || draftStorageKey(edit.key) !== key || typeof edit.source !== 'string' ||
          (edit.base !== null && typeof edit.base !== 'string') || edit.source === saved) continue
        return { edit, journal, raw, durable: true }
      } catch {
        // A broken older entry does not prevent recovery of the other copies.
      }
    }
    return undefined
  }

  function loadSource(legacySlug: string, anonymousSource?: string, legacyContext?: string): void {
    flushDraft()
    undoSource.value = null
    recoverable.value = null
    conflict.value = false
    draftError.value = ''
    const key = getKey()
    activeKey = key ? draftStorageKey(key) : ''
    if (!key) {
      setSource('')
      return
    }
    const saved = loadDraft(key)
    const recovery = edits.get(activeKey) ?? findRecovery(activeKey, saved)
    base = recovery ? recovery.edit.base : saved
    if (recovery) {
      edits.set(activeKey, recovery)
      setSource(recovery.edit.source)
      if (saved !== recovery.edit.base && saved !== recovery.edit.source) {
        setStatus(activeKey, recovery.durable ? CONFLICT : CONFLICT + SAVE_FAILED)
      } else {
        pending = recovery.edit
        flushDraft()
      }
      return
    }
    setSource(saved ?? LANGUAGE_TEMPLATES[key.language] ?? '')
    if (anonymousSource !== undefined) {
      if (saved === null) {
        restoreSource(anonymousSource)
      } else if (saved !== anonymousSource) {
        recoverable.value = { source: anonymousSource, label: '登录前的草稿' }
      }
    } else if (saved === null) {
      const legacy = legacySlug && loadLegacyDraft({ ...key, context: legacyContext ?? key.context }, legacySlug)
      if (legacy) recoverable.value = { source: legacy, label: '旧草稿' }
    }
  }

  function restoreSource(value: string): void {
    const key = getKey()
    if (!key) return
    setSource(value)
    pending = { key, source: value, base }
    flushDraft()
  }

  function resolveConflict(keepLocal: boolean): void {
    const key = getKey()
    const entry = edits.get(activeKey)
    if (!key || !entry) return
    const saved = loadDraft(key)
    if (keepLocal) {
      base = saved
      restoreSource(source.value)
    } else {
      clearTimeout(timer)
      pending = null
      edits.delete(activeKey)
      dropJournal(entry)
      if (entry.recovered) dropJournal(entry.recovered)
      base = saved
      setSource(saved ?? LANGUAGE_TEMPLATES[key.language] ?? '')
      setStatus(activeKey, '')
    }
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

  return {
    draftError, conflict, resolveConflict, undoSource, recoverable,
    flushDraft, loadSource, undoRestore, restoreCandidate,
  }
}
