/** 比赛题目绑定行：创建与编辑共用的行键、标号、校验与请求构造（A12）。 */

import type { ContestProblemWrite } from '@/api/contests'

export interface ContestBindingRow {
  /** 稳定行键：排序、删除与迟到响应都按此判断 */
  key: string
  label: string
  /** 十进制字符串；禁止 Number 转换 */
  problemId: string
  versionId: string
  /** 已有绑定的展示信息（来自 AdminContestDetail.problems） */
  title?: string
  slug?: string
  versionNo?: number
}

let rowKeySeq = 0

export function newBindingRow(
  init: Partial<Omit<ContestBindingRow, 'key'>> = {},
): ContestBindingRow {
  rowKeySeq += 1
  return {
    key: `binding-${rowKeySeq}`,
    label: init.label ?? '',
    problemId: init.problemId ?? '',
    versionId: init.versionId ?? '',
    title: init.title,
    slug: init.slug,
    versionNo: init.versionNo,
  }
}

/** 下一个可用标号（优先 A–Z，超出后用数字）。 */
export function nextLabel(rows: ContestBindingRow[]): string {
  const used = new Set(rows.map((row) => row.label.trim()).filter(Boolean))
  for (const char of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') {
    if (!used.has(char)) return char
  }
  return String(rows.length + 1)
}

export function validateBindingRows(rows: ContestBindingRow[]): string | null {
  if (rows.length === 0) return '至少绑定一道题目'
  if (rows.length > 30) return '最多绑定 30 道题目'
  const labels = new Set<string>()
  for (const [index, row] of rows.entries()) {
    const position = index + 1
    const label = row.label.trim()
    if (!/^[A-Z0-9]{1,8}$/.test(label)) {
      return `第 ${position} 行标号须为 1–8 位大写字母或数字`
    }
    if (labels.has(label)) return `题目标号 ${label} 重复`
    labels.add(label)
    if (!row.problemId) return `第 ${position} 行尚未选择题目`
    if (!row.versionId) return `第 ${position} 行尚未选择版本`
  }
  return null
}

/** 直接发送十进制字符串 ID，避免 JavaScript Number 舍入。 */
export function toContestProblemWrites(rows: ContestBindingRow[]): ContestProblemWrite[] {
  return rows.map((row) => ({
    problem_id: row.problemId,
    version_id: row.versionId,
    label: row.label.trim(),
  }))
}
