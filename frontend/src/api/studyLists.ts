import { apiFetch, type UnauthorizedOptions } from './http'
import type { components } from './schema'

type S = components['schemas']
export type StudyListSummary = S['StudyListSummary']
export type StudyListDetail = S['StudyListDetail']
export type StudyListMembership = S['StudyListMembership']
const base = '/users/me/problem-lists'
const listPath = (id: string) => `${base}/${encodeURIComponent(id)}`

export function getStudyLists(options: UnauthorizedOptions = {}): Promise<S['StudyListsResponse']> {
  return apiFetch(base, options)
}

export function getStudyList(id: string, page: number, options: UnauthorizedOptions = {}): Promise<StudyListDetail> {
  return apiFetch(listPath(id), { ...options, query: { page } })
}

export function getStudyMembership(problemId: string, options: UnauthorizedOptions = {}): Promise<S['StudyMembershipResponse']> {
  return apiFetch(`${base}/membership/${encodeURIComponent(problemId)}`, options)
}

export function createStudyList(body: S['StudyListCreate'], csrf: string, options: UnauthorizedOptions): Promise<StudyListSummary> {
  return apiFetch(base, { method: 'POST', body, csrf, ...options })
}

export function renameStudyList(id: string, name: string, csrf: string, options: UnauthorizedOptions): Promise<void> {
  return apiFetch(listPath(id), { method: 'PATCH', body: { name }, csrf, ...options })
}

export function deleteStudyList(id: string, csrf: string, options: UnauthorizedOptions): Promise<void> {
  return apiFetch(listPath(id), { method: 'DELETE', csrf, ...options })
}

export function setStudyMembership(
  id: string, problemId: string, added: boolean, csrf: string, options: UnauthorizedOptions,
): Promise<void> {
  return apiFetch(`${listPath(id)}/problems/${encodeURIComponent(problemId)}`, {
    method: added ? 'PUT' : 'DELETE', csrf, ...options,
  })
}
