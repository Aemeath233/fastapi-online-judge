/** 认证状态：CSRF 获取/重取、登录注册退出、当前用户与管理员判定。 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import * as authApi from '@/api/auth'
import type { MeResponse, User } from '@/api/auth'
import { ApiError, apiFetch } from '@/api/http'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<User | null>(null)
  const csrfToken = ref<string | null>(null)
  const meLoaded = ref(false)

  const isAuthenticated = computed(() => user.value !== null)
  const isAdmin = computed(() => user.value?.role === 'admin')

  async function ensureCsrf(force = false): Promise<string> {
    if (!csrfToken.value || force) {
      const resp = await authApi.getCsrf()
      csrfToken.value = resp.csrf_token
    }
    return csrfToken.value
  }

  /** 携带 CSRF 的写请求；令牌失效时自动重取并重试一次。 */
  async function write<T>(fn: (csrf: string) => Promise<T>): Promise<T> {
    const csrf = await ensureCsrf()
    try {
      return await fn(csrf)
    } catch (error) {
      if (error instanceof ApiError && error.code === 'CSRF_TOKEN_INVALID') {
        const refreshed = await ensureCsrf(true)
        return await fn(refreshed)
      }
      throw error
    }
  }

  async function loadMe(force = false): Promise<void> {
    if (meLoaded.value && !force) return
    try {
      const resp = await authApi.getMe()
      user.value = resp.user
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        user.value = null
      } else {
        throw error
      }
    } finally {
      meLoaded.value = true
    }
  }

  async function login(username: string, password: string): Promise<User> {
    const resp = await write((csrf) =>
      apiFetch<{ user: User }>('/auth/login', { method: 'POST', body: { username, password }, csrf }),
    )
    user.value = resp.user
    // 登录轮换会话：令牌已变化，强制重新获取
    csrfToken.value = null
    meLoaded.value = true
    return resp.user
  }

  async function register(username: string, password: string, nickname?: string): Promise<User> {
    const body = nickname ? { username, password, nickname } : { username, password }
    const resp = await write((csrf) =>
      apiFetch<{ user: User }>('/auth/register', { method: 'POST', body, csrf }),
    )
    user.value = resp.user
    csrfToken.value = null
    meLoaded.value = true
    return resp.user
  }

  async function logout(): Promise<void> {
    await write((csrf) => apiFetch<void>('/auth/logout', { method: 'POST', csrf }))
    user.value = null
    csrfToken.value = null
    meLoaded.value = false
  }

  async function changePassword(currentPassword: string, newPassword: string): Promise<void> {
    await write((csrf) =>
      apiFetch<void>('/auth/change-password', {
        method: 'POST',
        body: { current_password: currentPassword, new_password: newPassword },
        csrf,
      }),
    )
    // 服务端撤销全部会话
    user.value = null
    csrfToken.value = null
    meLoaded.value = false
  }

  async function updateNickname(nickname: string): Promise<MeResponse> {
    const resp = await write((csrf) =>
      apiFetch<MeResponse>('/users/me', { method: 'PATCH', body: { nickname }, csrf }),
    )
    user.value = resp.user
    return resp
  }

  return {
    user,
    csrfToken,
    isAuthenticated,
    isAdmin,
    ensureCsrf,
    loadMe,
    login,
    register,
    logout,
    changePassword,
    updateNickname,
  }
})
