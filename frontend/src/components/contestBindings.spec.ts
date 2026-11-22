/** A12：绑定行校验与请求构造（十进制字符串，禁止 Number 转换）。 */

import { describe, expect, it } from 'vitest'

import {
  newBindingRow,
  nextLabel,
  toContestProblemWrites,
  validateBindingRows,
} from '@/components/contestBindings'

const BIG = '9007199254740993'

function boundRow(label: string, problemId = '1', versionId = '2') {
  return newBindingRow({ label, problemId, versionId })
}

describe('contestBindings', () => {
  it('行键稳定且互不相同，标号按 A–Z 递增', () => {
    const first = newBindingRow({ label: 'A' })
    const second = newBindingRow({ label: 'B' })
    expect(first.key).not.toBe(second.key)
    expect(nextLabel([first, second])).toBe('C')
  })

  it('校验标号格式、重复、未选题目与未选版本', () => {
    expect(validateBindingRows([])).toBe('至少绑定一道题目')
    expect(validateBindingRows([newBindingRow({ label: 'a' })])).toContain('标号须为')
    expect(validateBindingRows([boundRow('A'), boundRow('A')])).toBe('题目标号 A 重复')
    expect(validateBindingRows([newBindingRow({ label: 'A' })])).toBe('第 1 行尚未选择题目')
    expect(
      validateBindingRows([newBindingRow({ label: 'A', problemId: '1' })]),
    ).toBe('第 1 行尚未选择版本')
    expect(validateBindingRows([boundRow('A')])).toBeNull()
  })

  it('直接发送字符串 ID，大编号不被 Number 舍入', () => {
    const writes = toContestProblemWrites([boundRow('A', BIG, '9007199254740994')])
    expect(writes).toEqual([
      { problem_id: BIG, version_id: '9007199254740994', label: 'A' },
    ])
    expect(typeof writes[0].problem_id).toBe('string')
  })
})
