/** 认证接口封装（types 来自后端真实 OpenAPI：pnpm gen:api）。 */

import { apiFetch, type UnauthorizedOptions } from './http'
import type { components } from './schema'

export type User = components['schemas']['User']
export type MeResponse = components['schemas']['MeResponse']
export type PublicProfile = components['schemas']['PublicProfile']
export type UserEnvelope = components['schemas']['UserEnvelope']
export type UpdateMeRequest = components['schemas']['UpdateMeRequest']
export type ActiveSessionItem = components['schemas']['ActiveSessionItem']
export type ActiveSessionsResponse = components['schemas']['ActiveSessionsResponse']
export type RevokeOtherSessionsResponse = components['schemas']['RevokeOtherSessionsResponse']
export type CsrfResponse = components['schemas']['CsrfResponse']
export type EmailVerification = Pick<
  components['schemas']['EmailBindRequest'],
  'email' | 'challenge_id' | 'code'
>
export type EmailPurpose = components['schemas']['EmailCodeRequest']['purpose']

export function getEmailStatus() {
  return apiFetch<components['schemas']['EmailStatusResponse']>('/auth/email/status')
}

export function requestEmailCode(email: string, purpose: EmailPurpose, csrf: string) {
  return apiFetch<components['schemas']['EmailCodeResponse']>('/auth/email/code', {
    method: 'POST',
    body: { email, purpose },
    csrf,
    notifyUnauthorized: false,
  })
}

export function getVerifiedEmail() {
  return apiFetch<components['schemas']['VerifiedEmailResponse']>('/auth/email', {
    notifyUnauthorized: false,
  })
}

export function bindVerifiedEmail(body: components['schemas']['EmailBindRequest'], csrf: string) {
  return apiFetch<components['schemas']['VerifiedEmailResponse']>('/auth/email/bind', {
    method: 'POST',
    body,
    csrf,
    notifyUnauthorized: false,
  })
}

export function getCsrf(): Promise<CsrfResponse> {
  return apiFetch<CsrfResponse>('/auth/csrf', { cache: 'no-store' })
}

export function login(body: { username: string; password: string }): Promise<UserEnvelope> {
  return apiFetch('/auth/login', { method: 'POST', body })
}

export function register(body: {
  username: string
  password: string
  nickname?: string
}): Promise<UserEnvelope> {
  return apiFetch('/auth/register', { method: 'POST', body })
}

export function logout(): Promise<void> {
  return apiFetch('/auth/logout', { method: 'POST' })
}

export function getMe(): Promise<UserEnvelope> {
  return apiFetch('/auth/me', { cache: 'no-store', notifyUnauthorized: false })
}

export function changePassword(body: {
  current_password: string
  new_password: string
}): Promise<void> {
  return apiFetch('/auth/change-password', { method: 'POST', body })
}

export function getMyProfile(options: UnauthorizedOptions = {}): Promise<MeResponse> {
  return apiFetch<MeResponse>('/users/me', options)
}

export function updateMyProfile(body: UpdateMeRequest): Promise<MeResponse> {
  return apiFetch<MeResponse>('/users/me', { method: 'PATCH', body })
}

export function getActiveSessions(options: UnauthorizedOptions = {}): Promise<ActiveSessionsResponse> {
  return apiFetch<ActiveSessionsResponse>('/auth/sessions', { cache: 'no-store', ...options })
}

export function revokeOtherSessions(
  csrf: string,
  options: UnauthorizedOptions = {},
): Promise<RevokeOtherSessionsResponse> {
  return apiFetch<RevokeOtherSessionsResponse>('/auth/sessions/others', {
    method: 'DELETE',
    csrf,
    ...options,
  })
}

export function revokeSession(
  sessionId: string,
  csrf: string,
  options: UnauthorizedOptions = {},
): Promise<void> {
  return apiFetch<void>(`/auth/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
    csrf,
    ...options,
  })
}
