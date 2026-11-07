// @vitest-environment jsdom
/** 草稿隔离：键包含用户/题目/语言/上下文，清理互不影响。 */

import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  clearDraft,
  draftStorageKey,
  loadDraft,
  loadPreferredLanguage,
  saveDraft,
  savePreferredLanguage,
} from '@/composables/drafts'

const base = { userId: '1', problemId: 'a-plus-b', language: 'cpp17', context: 'practice' }

describe('本地草稿隔离', () => {
  beforeEach(() => localStorage.clear())

  it('不同用户/题目/语言/上下文使用不同键', () => {
    const keys = [
      draftStorageKey(base),
      draftStorageKey({ ...base, userId: '2' }),
      draftStorageKey({ ...base, problemId: 'other' }),
      draftStorageKey({ ...base, language: 'python3' }),
      draftStorageKey({ ...base, context: 'contest' }),
    ]
    expect(new Set(keys).size).toBe(keys.length)
  })

  it('保存、读取与清理只影响对应键', () => {
    const other = { ...base, language: 'python3' }
    saveDraft(base, 'cpp code')
    saveDraft(other, 'python code')
    expect(loadDraft(base)).toBe('cpp code')
    expect(loadDraft(other)).toBe('python code')
    clearDraft(base)
    expect(loadDraft(base)).toBeNull()
    expect(loadDraft(other)).toBe('python code')
  })

  it('匿名与登录用户草稿隔离', () => {
    saveDraft({ ...base, userId: null }, 'anon')
    saveDraft(base, 'alice')
    expect(loadDraft({ ...base, userId: null })).toBe('anon')
    expect(loadDraft(base)).toBe('alice')
  })

  it('语言偏好按用户保存并恢复', () => {
    savePreferredLanguage('1', 'python3')
    expect(loadPreferredLanguage('1')).toBe('python3')
    expect(loadPreferredLanguage('2')).toBeNull()
  })

  it('保存与恢复逐字符一致（空串、中文、换行、C++ 模板与尖括号）', () => {
    const samples = [
      '',
      '中文注释\n第二行\r\n第三行',
      '#include <bits/stdc++.h>\ntemplate <class T> T f(T x) { return x; }',
      '  \n\t ',
    ]
    for (const sample of samples) {
      saveDraft(base, sample)
      expect(loadDraft(base)).toBe(sample)
    }
    clearDraft(base)
    expect(loadDraft(base)).toBeNull()
  })

  it('localStorage 写入失败时不抛出，编辑可继续', () => {
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError')
    })
    expect(() => saveDraft(base, 'still-editable')).not.toThrow()
    spy.mockRestore()
  })
})
