/** 比赛接口封装（公开 + 管理；类型来自后端 OpenAPI：pnpm gen:api）。 */

import { apiFetch, type UnauthorizedOptions } from './http'
import type { components } from './schema'

type S = components['schemas']

export type ContestStatus = S['ContestListItem']['status']
export type ContestPhase = S['ContestListItem']['phase']
export type ContestListItem = S['ContestListItem']
export type ContestDetail = S['ContestDetail']
export type ContestPage = S['Page_ContestListItem_']
export type RegistrationInfo = S['RegistrationInfo']
export type ContestProblemItem = S['ContestProblemItem']
export type ContestProblemListResponse = S['ContestProblemListResponse']
export type ContestProblemDetail = S['ContestProblemDetail']
export type ContestSubmissionCreate = S['ContestSubmissionCreate']
export type ContestSubmissionDetail = S['SubmissionDetail']
export type ContestSubmissionSummary = S['SubmissionSummary']
export type ContestSubmissionPage = S['Page_SubmissionSummary_']
export type SubmissionAccepted = S['SubmissionAccepted']
export type ContestStandingProblem = S['ContestStandingProblem']
export type ContestStandingsEntry = S['ContestStandingsEntry']
export type ContestStandingsResponse = S['ContestStandingsResponse']
export type AdminContestSummary = S['AdminContestSummary']
export type AdminContestDetail = S['AdminContestDetail']
export type AdminContestProblem = S['AdminContestProblem']
export type AdminContestPage = S['Page_AdminContestSummary_']
export type ContestProblemWrite = S['ContestProblemWrite']
export type ContestCreateRequest = S['ContestCreateRequest']
export type ContestUpdateRequest = S['ContestUpdateRequest']

export const CONTEST_PHASE_LABELS: Record<ContestPhase, string> = {
  upcoming: '未开始',
  running: '进行中',
  ended: '已结束',
}

export const CONTEST_STATUS_LABELS: Record<ContestStatus, string> = {
  draft: '草稿',
  published: '已发布',
  cancelled: '已取消',
}

export const STANDING_STATUS_LABELS: Record<ContestStandingProblem['status'], string> = {
  solved: '通过',
  failed: '未通过',
  pending: '判题中',
  untouched: '未提交',
}

export function standingStatusType(
  status: ContestStandingProblem['status'],
): 'success' | 'danger' | 'warning' | 'info' {
  if (status === 'solved') return 'success'
  if (status === 'pending') return 'warning'
  if (status === 'failed') return 'danger'
  return 'info'
}

/** 报名状态展示：未登录 / 已报名 / 未报名。 */
export function registrationLabel(registration: RegistrationInfo | null): string {
  if (!registration) return '未登录'
  return registration.registered ? '已报名' : '未报名'
}

/** 榜单结算状态：存在待判提交或未确认 SE 时为临时榜。 */
export function contestSettlementLabel(provisional: boolean): string {
  return provisional ? '暂定排名' : '当前排名'
}

/** 罚时秒数展示（mm 分 ss 秒）。 */
export function formatPenaltySeconds(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds))
  const minutes = Math.floor(total / 60)
  const rest = total % 60
  if (minutes === 0) return `${rest} 秒`
  return rest === 0 ? `${minutes} 分` : `${minutes} 分 ${rest} 秒`
}

/** ISO 时间 -> datetime-local 输入值（本地时区展示）。 */
export function toDateTimeLocal(iso: string | null | undefined): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours(),
  )}:${pad(date.getMinutes())}`
}

/** datetime-local 输入值 -> 带时区的 ISO（UTC）。 */
export function fromDateTimeLocal(value: string): string | null {
  if (!value) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date.toISOString()
}

export interface ContestListParams {
  phase?: ContestPhase | null
  page?: number
  page_size?: number
}

export function listContests(params: ContestListParams = {}, options: UnauthorizedOptions = {}): Promise<ContestPage> {
  return apiFetch('/contests', {
    ...options,
    query: {
      phase: params.phase ?? undefined,
      page: params.page,
      page_size: params.page_size,
    },
  })
}

export function getContest(id: string, options: UnauthorizedOptions = {}): Promise<ContestDetail> {
  return apiFetch(`/contests/${encodeURIComponent(id)}`, options)
}

export function registerContest(id: string, csrf: string | null, options: UnauthorizedOptions = {}): Promise<ContestDetail> {
  return apiFetch(`/contests/${encodeURIComponent(id)}/registration`, {
    method: 'POST',
    csrf,
    ...options,
  })
}

export function unregisterContest(id: string, csrf: string | null, options: UnauthorizedOptions = {}): Promise<void> {
  return apiFetch(`/contests/${encodeURIComponent(id)}/registration`, {
    method: 'DELETE',
    csrf,
    ...options,
  })
}

export function listContestProblems(id: string, options: UnauthorizedOptions = {}): Promise<ContestProblemListResponse> {
  return apiFetch(`/contests/${encodeURIComponent(id)}/problems`, options)
}

export function getContestProblem(id: string, label: string, options: UnauthorizedOptions = {}): Promise<ContestProblemDetail> {
  return apiFetch(
    `/contests/${encodeURIComponent(id)}/problems/${encodeURIComponent(label)}`,
    options,
  )
}

export function createContestSubmission(
  id: string,
  body: ContestSubmissionCreate,
  idempotencyKey: string,
  csrf: string | null,
  options: { notifyUnauthorized?: boolean } = {},
): Promise<SubmissionAccepted> {
  return apiFetch(`/contests/${encodeURIComponent(id)}/submissions`, {
    method: 'POST',
    body,
    csrf,
    headers: { 'Idempotency-Key': idempotencyKey },
    notifyUnauthorized: options.notifyUnauthorized,
  })
}

export interface ContestSubmissionListParams {
  page?: number
  page_size?: number
  username?: string
  problem_label?: string
}

export function listContestSubmissions(
  id: string,
  params: ContestSubmissionListParams = {},
  options: UnauthorizedOptions = {},
): Promise<ContestSubmissionPage> {
  return apiFetch(`/contests/${encodeURIComponent(id)}/submissions`, {
    ...options,
    query: {
      page: params.page,
      page_size: params.page_size,
      username: params.username || undefined,
      problem_label: params.problem_label,
    },
  })
}

/** 详情可能是 Detail（本人/管理员）或 Summary；比赛路由统一返回二者之一。 */
export function getContestSubmission(
  id: string,
  submissionId: string,
  options: UnauthorizedOptions = {},
): Promise<ContestSubmissionDetail | ContestSubmissionSummary> {
  return apiFetch(
    `/contests/${encodeURIComponent(id)}/submissions/${encodeURIComponent(submissionId)}`,
    options,
  )
}

export function getContestSubmissionSource(
  id: string,
  submissionId: string,
  options: UnauthorizedOptions = {},
): Promise<S['SubmissionSource']> {
  return apiFetch(
    `/contests/${encodeURIComponent(id)}/submissions/${encodeURIComponent(submissionId)}/source`,
    options,
  )
}

export function getContestStandings(
  id: string,
  page = 1,
  pageSize = 20,
  options: UnauthorizedOptions = {},
): Promise<ContestStandingsResponse> {
  return apiFetch(`/contests/${encodeURIComponent(id)}/standings`, {
    query: { page, page_size: pageSize },
    ...options,
  })
}

export interface AdminContestListParams {
  status?: ContestStatus | null
  page?: number
  page_size?: number
}

export function adminListContests(params: AdminContestListParams = {}, options: UnauthorizedOptions = {}): Promise<AdminContestPage> {
  return apiFetch('/admin/contests', {
    ...options,
    query: {
      status: params.status ?? undefined,
      page: params.page,
      page_size: params.page_size,
    },
  })
}

export function adminCreateContest(
  body: ContestCreateRequest,
  csrf: string | null,
): Promise<AdminContestDetail> {
  return apiFetch('/admin/contests', { method: 'POST', body, csrf })
}

export function adminGetContest(id: string): Promise<AdminContestDetail> {
  return apiFetch(`/admin/contests/${encodeURIComponent(id)}`)
}

export function adminUpdateContest(
  id: string,
  body: ContestUpdateRequest,
  csrf: string | null,
): Promise<AdminContestDetail> {
  return apiFetch(`/admin/contests/${encodeURIComponent(id)}`, { method: 'PATCH', body, csrf })
}

export function adminPublishContest(id: string, csrf: string | null): Promise<AdminContestDetail> {
  return apiFetch(`/admin/contests/${encodeURIComponent(id)}/publish`, {
    method: 'POST',
    csrf,
  })
}

export function adminCancelContest(id: string, csrf: string | null): Promise<AdminContestDetail> {
  return apiFetch(`/admin/contests/${encodeURIComponent(id)}/cancel`, {
    method: 'POST',
    csrf,
  })
}
