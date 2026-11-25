/** 提交与评测接口（P3/P4；类型来自 OpenAPI）。 */

import { apiFetch, type UnauthorizedOptions } from './http'
import type { components } from './schema'

type S = components['schemas']

export type SubmissionAccepted = S['SubmissionAccepted']
export type SubmissionDetail = S['SubmissionDetail']
export type SubmissionSummary = S['SubmissionSummary']
export type SubmissionSource = S['SubmissionSource']
export type CaseResult = S['CaseResult']
export type RunInfo = S['RunInfo']
export type SubmissionPage = S['Page_SubmissionSummary_']
export type RunPage = S['Page_RunInfo_']
export type Verdict = NonNullable<S['RunInfo']['verdict']>
export type RunState = S['RunInfo']['state']

export interface SubmissionListParams {
  problem_id?: string
  user_id?: string
  username?: string
  language_key?: string | null
  verdict?: string | null
  page?: number
  page_size?: number
  mine?: boolean
}

export function createSubmission(
  body: { problem_id: string; language_key: string; source_code: string },
  idempotencyKey: string,
  csrf: string | null,
  options: ReadOptions = {},
): Promise<SubmissionAccepted> {
  return apiFetch('/submissions', {
    method: 'POST',
    body,
    csrf,
    headers: { 'Idempotency-Key': idempotencyKey },
    notifyUnauthorized: options.notifyUnauthorized,
  })
}

export function listSubmissions(
  params: SubmissionListParams = {},
  options: UnauthorizedOptions = {},
): Promise<SubmissionPage> {
  return apiFetch('/submissions', {
    notifyUnauthorized: options.notifyUnauthorized,
    query: {
      problem_id: params.problem_id || undefined,
      user_id: params.user_id || undefined,
      username: params.username || undefined,
      language_key: params.language_key ?? undefined,
      verdict: params.verdict ?? undefined,
      page: params.page,
      page_size: params.page_size,
      mine: params.mine ? 'true' : undefined,
    },
  })
}

/** 详情可能是 Detail（本人/管理员）或 Summary（其他人/匿名）。 */
export interface ReadOptions {
  /** false：401 交调用方按归属处理，不触发全局会话处理器（A11R） */
  notifyUnauthorized?: boolean
}

export function getSubmission(
  id: string,
  options: ReadOptions = {},
): Promise<SubmissionDetail | SubmissionSummary> {
  return apiFetch(`/submissions/${encodeURIComponent(id)}`, {
    notifyUnauthorized: options.notifyUnauthorized,
  })
}

export function getSubmissionSource(id: string): Promise<SubmissionSource> {
  return apiFetch(`/submissions/${encodeURIComponent(id)}/source`)
}

export function getSubmissionRuns(
  id: string,
  page = 1,
  pageSize = 20,
): Promise<RunPage> {
  return apiFetch(`/submissions/${encodeURIComponent(id)}/runs`, {
    query: { page, page_size: pageSize },
  })
}

export const VERDICT_LABELS: Record<string, string> = {
  AC: '通过',
  WA: '答案错误',
  CE: '编译错误',
  TLE: '超时',
  MLE: '内存超限',
  OLE: '输出超限',
  RE: '运行错误',
  SE: '系统错误',
  SKIPPED: '跳过',
}

export const STATE_LABELS: Record<string, string> = {
  QUEUED: '排队中',
  COMPILING: '编译中',
  RUNNING: '运行中',
  FINISHED: '已完成',
}

export function verdictType(verdict: string | null): 'success' | 'danger' | 'warning' | 'info' {
  if (verdict === 'AC') return 'success'
  if (verdict === 'CE' || verdict === 'SE') return 'warning'
  if (verdict === 'SKIPPED') return 'info'
  return 'danger'
}
