/** A10 管理员账号接口（API_CONTRACT §3.3）：列表、启用/禁用与一次性重置凭据。 */

import { apiFetch, type UnauthorizedOptions } from './http'
import type { components } from './schema'

type S = components['schemas']

export type AdminUser = S['User']
export type AdminUserPage = S['Page_User_']
export type AdminUserActionResponse = S['AdminUserActionResponse']
export type AdminResetCredentialsResponse = S['AdminResetCredentialsResponse']

export function listAdminUsers(params: {
  page?: number
  page_size?: number
  q?: string
}, options: UnauthorizedOptions = {}): Promise<AdminUserPage> {
  return apiFetch('/admin/users', { ...options, query: params })
}

export function disableUser(userId: string, csrf: string): Promise<AdminUserActionResponse> {
  return apiFetch(`/admin/users/${encodeURIComponent(userId)}/disable`, {
    method: 'POST',
    csrf,
  })
}

export function enableUser(userId: string, csrf: string): Promise<AdminUserActionResponse> {
  return apiFetch(`/admin/users/${encodeURIComponent(userId)}/enable`, {
    method: 'POST',
    csrf,
  })
}

export function issueResetCredentials(
  userId: string,
  csrf: string,
): Promise<AdminResetCredentialsResponse> {
  return apiFetch(`/admin/users/${encodeURIComponent(userId)}/reset-credentials`, {
    method: 'POST',
    csrf,
  })
}
