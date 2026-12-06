/** 题库接口封装（公开 + 管理；类型来自后端 OpenAPI：pnpm gen:api）。 */

import { apiFetch, apiUpload, type UnauthorizedOptions } from './http'
import type { components } from './schema'

type S = components['schemas']

export type Tag = S['Tag']
export type TagListResponse = S['TagListResponse']
export type Difficulty = S['ProblemListItem']['difficulty']
export type Visibility = S['AdminProblemDetail']['visibility']
export type ProblemStatus = S['AdminProblemDetail']['status']
export type VersionStatus = S['AdminVersionSummary']['status']
export type ProblemListItem = S['ProblemListItem']
export type PracticeStatus = NonNullable<S['ProblemListItem']['my_practice_status']>
export type ProblemDetail = S['ProblemDetail']
export type ProblemPage = S['Page_ProblemListItem_']
export type AdminProblemDetail = S['AdminProblemDetail']
export type AdminProblemPage = S['Page_AdminProblemDetail_']
export type PublishProblemBatchRequest = S['PublishProblemBatchRequest']
export type PublishProblemBatchResponse = S['PublishProblemBatchResponse']
export type ProblemBatchUpdateRequest = S['ProblemBatchUpdateRequest']
export type ProblemBatchUpdateResponse = S['ProblemBatchUpdateResponse']
export type PublishProblemEditRequest = S['PublishProblemEditRequest']
export type PublishProblemEditResponse = S['PublishProblemEditResponse']
export type AdminVersionSummary = S['AdminVersionSummary']
export type AdminVersionDetail = S['AdminVersionDetail']
export type VersionListResponse = S['VersionListResponse']
export type Limits = S['Limits']
export type SampleInput = S['SampleInput']
export type Checker = S['AdminVersionDetail']['checker']
export type CreateProblemRequest = S['CreateProblemRequest']
export type UpdateProblemRequest = S['UpdateProblemRequest']
export type UpdateVersionRequest = S['UpdateVersionRequest']
export type ValidationReport = S['ValidationReport']
export type TestSuiteUploadResponse = S['TestSuiteUploadResponse']

/** 语言 key -> 展示名（V1 固定语言，契约 §2） */
export const LANGUAGE_LABELS: Record<string, string> = {
  cpp17: 'C++17',
  python3: 'Python 3',
  java21: 'Java 21',
}

export const DIFFICULTY_LABELS: Record<Difficulty, string> = {
  easy: '简单',
  medium: '中等',
  hard: '困难',
}

export const PROBLEM_STATUS_LABELS: Record<ProblemStatus, string> = {
  draft: '草稿',
  published: '已发布',
  archived: '已归档',
}

export type ProblemSort = 'id_asc' | 'id_desc' | 'difficulty_asc' | 'difficulty_desc' | 'acceptance_asc' | 'acceptance_desc'

export interface PublicListParams {
  sort?: ProblemSort
  pick?: boolean
  q?: string
  difficulty?: Difficulty | null
  slugs?: string[]
  ids?: string[]
  /** 标签 ID 按字符串透传（BigId 序列化为字符串，避免 Number 精度丢失） */
  tag?: string | null
  practice_status?: PracticeStatus | null
  page?: number
  page_size?: number
}

export type ListProblemsOptions = UnauthorizedOptions

export function getTags(): Promise<TagListResponse> {
  return apiFetch('/tags')
}

export function listProblems(
  params: PublicListParams = {},
  options: ListProblemsOptions = {},
): Promise<ProblemPage> {
  return apiFetch('/problems', {
    query: {
      q: params.q || undefined,
      sort: params.sort,
      pick: params.pick === true ? 'true' : undefined,
      difficulty: params.difficulty ?? undefined,
      slugs: params.slugs,
      ids: params.ids,
      tag: params.tag ?? undefined,
      practice_status: params.practice_status ?? undefined,
      page: params.page,
      page_size: params.page_size,
    },
    ...options,
  })
}

export function getProblem(slug: string): Promise<ProblemDetail> {
  return apiFetch(`/problems/${encodeURIComponent(slug)}`)
}

export interface AdminListParams {
  q?: string
  status?: ProblemStatus | null
  visibility?: Visibility | null
  include_archived?: boolean
  page?: number
  page_size?: number
}

export function adminListProblems(params: AdminListParams = {}, options: UnauthorizedOptions = {}): Promise<AdminProblemPage> {
  return apiFetch('/admin/problems', {
    ...options,
    query: {
      q: params.q || undefined,
      status: params.status ?? undefined,
      visibility: params.visibility ?? undefined,
      include_archived: params.include_archived?.toString(),
      page: params.page,
      page_size: params.page_size,
    },
  })
}

export function createProblem(
  body: CreateProblemRequest,
  csrf: string | null,
  options: UnauthorizedOptions = {},
): Promise<AdminProblemDetail> {
  return apiFetch('/admin/problems', { method: 'POST', body, csrf, ...options })
}

export function publishProblemBatch(
  body: PublishProblemBatchRequest,
  csrf: string,
  options: UnauthorizedOptions = {},
): Promise<PublishProblemBatchResponse> {
  return apiFetch('/admin/problems/publish-batch', { method: 'POST', body, csrf, ...options })
}

export function updateProblemBatch(
  body: ProblemBatchUpdateRequest,
  csrf: string,
  options: UnauthorizedOptions = {},
): Promise<ProblemBatchUpdateResponse> {
  return apiFetch('/admin/problems/update-batch', { method: 'POST', body, csrf, ...options })
}

export function publishProblemEdit(
  id: string,
  body: PublishProblemEditRequest,
  csrf: string,
  options: UnauthorizedOptions = {},
): Promise<PublishProblemEditResponse> {
  return apiFetch(`/admin/problems/${id}/publish`, { method: 'POST', body, csrf, ...options })
}

export function adminGetProblem(
  id: string,
  options: UnauthorizedOptions = {},
): Promise<AdminProblemDetail> {
  return apiFetch(`/admin/problems/${id}`, options)
}

export function updateProblem(
  id: string,
  body: UpdateProblemRequest,
  csrf: string | null,
  options: UnauthorizedOptions = {},
): Promise<AdminProblemDetail> {
  return apiFetch(`/admin/problems/${id}`, { method: 'PATCH', body, csrf, ...options })
}

export function archiveProblem(
  id: string,
  csrf: string | null,
  options: UnauthorizedOptions = {},
): Promise<void> {
  return apiFetch(`/admin/problems/${id}`, { method: 'DELETE', csrf, ...options })
}

export function createVersion(
  problemId: string,
  changeNote: string | null,
  csrf: string | null,
  options: UnauthorizedOptions = {},
): Promise<AdminVersionDetail> {
  return apiFetch(`/admin/problems/${problemId}/versions`, {
    method: 'POST',
    body: { change_note: changeNote },
    csrf,
    ...options,
  })
}

export function listVersions(problemId: string): Promise<VersionListResponse> {
  return apiFetch(`/admin/problems/${problemId}/versions`)
}

export function adminGetVersion(
  id: string,
  options: UnauthorizedOptions = {},
): Promise<AdminVersionDetail> {
  return apiFetch(`/admin/versions/${id}`, options)
}

export function updateVersion(
  id: string,
  body: UpdateVersionRequest,
  csrf: string | null,
  options: UnauthorizedOptions = {},
): Promise<AdminVersionDetail> {
  return apiFetch(`/admin/versions/${id}`, { method: 'PATCH', body, csrf, ...options })
}

export function publishVersion(
  id: string,
  csrf: string | null,
  options: UnauthorizedOptions = {},
): Promise<AdminVersionDetail> {
  return apiFetch(`/admin/versions/${id}/publish`, { method: 'POST', csrf, ...options })
}

export function uploadTestSuite(
  problemId: string,
  file: File,
  csrf: string | null,
  options: UnauthorizedOptions = {},
): Promise<TestSuiteUploadResponse> {
  const form = new FormData()
  form.append('file', file, file.name)
  return apiUpload(`/admin/problems/${problemId}/test-suites`, form, csrf, options)
}

export function importProblemPackage(
  file: File,
  csrf: string,
  options: UnauthorizedOptions = {},
): Promise<components['schemas']['ProblemImportResponse']> {
  const form = new FormData()
  form.append('file', file, file.name)
  return apiUpload('/admin/problems/import', form, csrf, options)
}

export function getTestSuite(id: string): Promise<ValidationReport> {
  return apiFetch(`/admin/test-suites/${id}`)
}
