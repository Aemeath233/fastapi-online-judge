// @vitest-environment jsdom
/** 草稿隔离：键包含用户/题目/语言/上下文，清理互不影响。 */

import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  draftStorageKey,
  LANGUAGE_TEMPLATES,
  legacyPracticeDrafts,
  loadDraft,
  loadPreferredLanguage,
  recentPracticeDrafts,
  saveDraft,
  savePreferredLanguage,
} from '@/composables/drafts'

const base = { userId: '1', problemId: '1', language: 'cpp17', context: 'practice' }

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

  it('保存与读取按语言隔离', () => {
    const other = { ...base, language: 'python3' }
    saveDraft(base, 'cpp code')
    saveDraft(other, 'python code')
    expect(loadDraft(base)).toBe('cpp code')
    expect(loadDraft(other)).toBe('python code')
    localStorage.removeItem(draftStorageKey(base))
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

  it('继续做题按稳定 ID 恢复最近语言，旧版 Slug 草稿可单独查看', () => {
    localStorage.setItem('oj:draft:v1:1:legacy:python3:practice', 'print(42)')
    localStorage.setItem(draftStorageKey({ ...base, problemId: '2' }), 'another draft')
    localStorage.setItem(draftStorageKey(base), 'int main() {}')
    const current = { ...base, language: 'python3' }
    saveDraft(current, 'print(123)')
    saveDraft({ ...base, problemId: '3', userId: '2' }, 'private code')
    saveDraft({ ...base, problemId: '4', context: 'contest:1:A' }, 'contest code')
    saveDraft({ ...base, problemId: '5' }, LANGUAGE_TEMPLATES.cpp17!)

    expect(recentPracticeDrafts('1').map(({ problemId, language }) => [problemId, language])).toEqual([
      ['1', 'python3'],
      ['2', 'cpp17'],
    ])
    expect(legacyPracticeDrafts('1')).toEqual([{ slug: 'legacy', language: 'python3', source: 'print(42)' }])
    localStorage.removeItem(draftStorageKey(current))
    expect(recentPracticeDrafts('1').find(({ problemId }) => problemId === base.problemId)?.language).toBe('cpp17')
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
    localStorage.removeItem(draftStorageKey(base))
    expect(loadDraft(base)).toBeNull()
  })

  it('localStorage 写入失败时不抛出，编辑可继续', () => {
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError')
    })
    expect(saveDraft(base, 'still-editable')).toBe(false)
    spy.mockRestore()
  })
})
