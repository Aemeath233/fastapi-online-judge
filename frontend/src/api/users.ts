/** 语言环境与用户公开主页接口。 */

import { apiFetch, type RequestOptions } from './http'
import type { components } from './schema'

type S = components['schemas']

export type Language = S['Language']
export type LanguageListResponse = S['LanguageListResponse']
export type PublicProfile = S['PublicProfile']
export type SolvedProblemItem = S['SolvedProblemItem']
export type SolvedProblemsResponse = S['SolvedProblemsResponse']
export type SubmissionActivityResponse = S['SubmissionActivityResponse']

export function getLanguages(): Promise<LanguageListResponse> {
  return apiFetch('/languages')
}

export function getPublicProfile(username: string): Promise<PublicProfile> {
  return apiFetch(`/users/${encodeURIComponent(username)}`)
}

export function getSolvedProblems(username: string): Promise<SolvedProblemsResponse> {
  return apiFetch(`/users/${encodeURIComponent(username)}/solved`)
}

export function getMySubmissionActivity(
  options: Pick<RequestOptions, 'signal' | 'notifyUnauthorized'> = {},
): Promise<SubmissionActivityResponse> {
  return apiFetch('/users/me/activity', options)
}
