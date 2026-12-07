/** 认证状态：CSRF 获取/重取、登录注册退出、会话恢复（R5/R6）。 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import * as authApi from '@/api/auth'
import type { EmailVerification, MeResponse, User, UserEnvelope } from '@/api/auth'
import { ApiError, apiFetch } from '@/api/http'

/** 会话状态机（R6）：uninitialized -> loading -> authenticated | anonymous */
export type SessionStatus = 'uninitialized' | 'loading' | 'authenticated' | 'anonymous'
export class SessionStaleError extends Error {}
export const SESSION_CHANGE_KEY = 'oj:auth:changed'

function announceSessionChange(): void {
  try {
    localStorage.setItem(SESSION_CHANGE_KEY, typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID() : String(Math.random()))
  } catch {
    // 写请求仍由服务端返回的会话绑定保护。
  }
}

export const useAuthStore = defineStore('auth', () => {
  const user = ref<User | null>(null)
  const csrfToken = ref<string | null>(null)
  const sessionStatus = ref<SessionStatus>('uninitialized')
  // 会话代次（A13R）：登录/退出/改密/失效均递增，用于作废旧页面操作
  const sessionGeneration = ref(0)

  const isAuthenticated = computed(() => user.value !== null)
  const isAdmin = computed(() => user.value?.role === 'admin')

  // 会话恢复序号：登录/注册/退出/改密后递增，作废仍在途的恢复响应（R6 迟到响应）
  let sessionSeq = 0
  let initPromise: Promise<void> | null = null
  let refreshPromise: Promise<void> | null = null
  // CSRF 获取合并与作废：并发调用共享同一请求；轮换后在途响应不得回填旧令牌
  let csrfPromise: Promise<string> | null = null
  let csrfSeq = 0
  let sessionBinding: string | null = null

  interface SessionTicket {
    version: number
    userId: string | null
  }

  function currentTicket(): SessionTicket {
    return { version: sessionSeq, userId: user.value?.id ?? null }
  }

  function ticketValid(ticket: SessionTicket): boolean {
    return sessionSeq === ticket.version && (user.value?.id ?? null) === ticket.userId
  }

  function isAuthExpiry(error: unknown): boolean {
    return (
      error instanceof ApiError &&
      (error.code === 'AUTH_REQUIRED' || error.code === 'SESSION_EXPIRED')
    )
  }

  async function ensureCsrf(force = false, bootstrap = false): Promise<string> {
    if (csrfToken.value && !force) return csrfToken.value
    if (csrfPromise) {
      const token = await csrfPromise
      if (!bootstrap && csrfToken.value !== token) throw new SessionStaleError()
      return token
    }
    const mySeq = ++csrfSeq
    const ticket = currentTicket()
    const request = authApi.getCsrf().then(async (resp) => {
      if (mySeq !== csrfSeq || !ticketValid(ticket)) throw new SessionStaleError()
      if (!bootstrap && (resp.user_id !== ticket.userId ||
        (sessionBinding !== null && sessionBinding !== resp.session_binding))) {
        await syncExternalSession()
        throw new SessionStaleError()
      }
      if (resp.user_id === ticket.userId) {
        sessionBinding = resp.session_binding
        csrfToken.value = resp.csrf_token
      }
      return resp.csrf_token
    })
    csrfPromise = request
    // 旧会话的 finally 只清理自己持有的 Promise，不能释放新会话的在途请求
    void request.then(
      () => {
        if (csrfPromise === request) csrfPromise = null
      },
      () => {
        if (csrfPromise === request) csrfPromise = null
      },
    )
    return request
  }

  /**
   * 携带 CSRF 的写请求；令牌失效时自动重取并重试一次。
   * 首次取 CSRF 后与刷新令牌重试前后都复核会话归属。
   */
  async function write<T>(
    fn: (csrf: string) => Promise<T>,
    options: { ticket?: SessionTicket } = {},
  ): Promise<T> {
    const ticket = options.ticket ?? currentTicket()
    if (!ticketValid(ticket)) throw new SessionStaleError()
    const csrf = await ensureCsrf()
    if (!ticketValid(ticket)) throw new SessionStaleError()
    try {
      const result = await fn(csrf)
      if (!ticketValid(ticket)) throw new SessionStaleError()
      return result
    } catch (error) {
      if (error instanceof ApiError && error.code === 'CSRF_TOKEN_INVALID') {
        // 旧会话失效后不得刷新新会话令牌再重发旧请求
        if (!ticketValid(ticket)) throw new SessionStaleError()
        const refreshed = await ensureCsrf(true)
        if (!ticketValid(ticket)) throw new SessionStaleError()
        const result = await fn(refreshed)
        if (!ticketValid(ticket)) throw new SessionStaleError()
        return result
      }
      throw error
    }
  }

  /** 会话变化：作废在途恢复与 CSRF 响应（登录/注册/退出/改密后调用）。 */
  function invalidateSession(): void {
    sessionSeq += 1
    sessionGeneration.value += 1
    csrfSeq += 1
    initPromise = null
    refreshPromise = null
    csrfPromise = null
    csrfToken.value = null
    sessionBinding = null
  }

  /**
   * 首次导航恢复会话（R6）：并发导航共享同一 Promise；304/401 与网络错误区分——
   * 仅 AUTH_REQUIRED/SESSION_EXPIRED 才判定匿名，网络失败保持未初始化并抛出，
   * 不伪造登录失效。在途结果过期（seq 不匹配）时直接丢弃。
   */
  async function initSession(): Promise<void> {
    if (sessionStatus.value === 'authenticated') return
    if (initPromise) return initPromise
    const mySeq = ++sessionSeq
    sessionStatus.value = 'loading'
    initPromise = (async () => {
      try {
        try {
          await ensureCsrf(false, true)
        } catch {
          if (mySeq === sessionSeq) sessionStatus.value = 'uninitialized'
          return // 网络失败：不改变登录态，留待下一次导航重试
        }
        try {
          const resp = await authApi.getMe()
          if (mySeq !== sessionSeq) return // 期间已发生会话变化，丢弃迟到响应
          if (sessionBinding !== resp.session_binding) {
            csrfSeq += 1
            csrfPromise = null
            csrfToken.value = null
          }
          sessionBinding = resp.session_binding
          user.value = resp.user
          sessionStatus.value = 'authenticated'
        } catch (error) {
          if (mySeq !== sessionSeq) return
          if (
            error instanceof ApiError &&
            (error.code === 'AUTH_REQUIRED' || error.code === 'SESSION_EXPIRED')
          ) {
            user.value = null
            sessionStatus.value = 'anonymous'
          } else {
            // 网络/服务端错误：不伪造匿名态；抛出让导航中止而非跳登录
            sessionStatus.value = 'uninitialized'
            throw error
          }
        }
      } finally {
        // 任何路径（含 CSRF 首次失败提前返回）都必须释放，否则后续导航
        // 会一直拿到已结算的旧 Promise，会话恢复永远无法重试
        if (mySeq === sessionSeq) initPromise = null
      }
    })()
    return initPromise
  }

  /** 401 会话失效：清空登录态（全局处理器与按调用校验后共用）。 */
  function expireSession(): void {
    invalidateSession()
    user.value = null
    sessionStatus.value = 'anonymous'
  }

  function refreshSession(): Promise<void> {
    if (refreshPromise) return refreshPromise
    if (initPromise) return initPromise
    const ticket = currentTicket()
    const request = authApi.getMe().then(
      ({ user: next, session_binding }) => {
        if (!ticketValid(ticket)) return
        if (user.value?.id !== next.id || user.value?.role !== next.role ||
          sessionBinding !== session_binding) invalidateSession()
        sessionBinding = session_binding
        user.value = next
        sessionStatus.value = 'authenticated'
      },
      (error: unknown) => {
        if (!ticketValid(ticket) || !isAuthExpiry(error)) return
        if (user.value || sessionStatus.value !== 'anonymous') expireSession()
      },
    ).finally(() => {
      if (refreshPromise === request) refreshPromise = null
    })
    refreshPromise = request
    return request
  }

  function syncExternalSession(): Promise<void> {
    invalidateSession()
    user.value = null
    sessionStatus.value = 'uninitialized'
    return refreshSession()
  }

  function acceptLogin(resp: UserEnvelope): void {
    invalidateSession()
    sessionBinding = resp.session_binding
    user.value = resp.user
    sessionStatus.value = 'authenticated'
    announceSessionChange()
  }

  async function login(username: string, password: string): Promise<User> {
    const resp = await write((csrf) =>
      apiFetch<UserEnvelope>('/auth/login', { method: 'POST', body: { username, password }, csrf }),
    )
    acceptLogin(resp)
    return resp.user
  }

  async function register(
    username: string,
    password: string,
    nickname?: string,
    proof?: EmailVerification,
    isCurrent: () => boolean = () => true,
  ): Promise<User | null> {
    const ticket = currentTicket()
    const body = { username, password, nickname, ...proof }
    let resp: UserEnvelope
    try {
      resp = await write((csrf) => {
        if (!isCurrent()) throw new SessionStaleError()
        return apiFetch('/auth/register', { method: 'POST', body, csrf, notifyUnauthorized: false })
      }, { ticket })
    } catch (error) {
      if (error instanceof SessionStaleError || !ticketValid(ticket) || !isCurrent()) return null
      throw error
    }
    if (!ticketValid(ticket)) return null
    // When an already-sent registration succeeds, the browser received a new cookie.
    acceptLogin(resp)
    return resp.user
  }

  async function logout(): Promise<boolean> {
    const ticket = currentTicket()
    try {
      await write(
        (csrf) =>
          apiFetch<void>('/auth/logout', {
            method: 'POST',
            csrf,
            notifyUnauthorized: false,
          }),
        { ticket },
      )
    } catch (error) {
      if (error instanceof SessionStaleError) return false
      if (isAuthExpiry(error)) {
        if (!ticketValid(ticket)) return false
        expireSession()
        return true
      }
      throw error
    }
    if (!ticketValid(ticket)) return false
    expireSession()
    announceSessionChange()
    return true
  }

  async function changePassword(currentPassword: string, newPassword: string): Promise<boolean> {
    const ticket = currentTicket()
    try {
      await write(
        (csrf) =>
          apiFetch<void>('/auth/change-password', {
            method: 'POST',
            body: { current_password: currentPassword, new_password: newPassword },
            csrf,
            notifyUnauthorized: false,
          }),
        { ticket },
      )
    } catch (error) {
      if (error instanceof SessionStaleError) return false
      if (isAuthExpiry(error)) {
        if (ticketValid(ticket)) expireSession()
        return false
      }
      throw error
    }
    if (!ticketValid(ticket)) return false
    // 服务端撤销全部会话
    expireSession()
    announceSessionChange()
    return true
  }

  /** 匿名一次性凭据重置；成功后服务端撤销全部会话，本地同步清空会话与 CSRF。 */
  async function resetPassword(token: string, newPassword: string): Promise<void> {
    await write((csrf) =>
      apiFetch<void>('/auth/reset-password/complete', {
        method: 'POST',
        body: { token, new_password: newPassword },
        csrf,
      }),
    )
    expireSession()
    announceSessionChange()
  }

  async function resetEmailPassword(
    proof: EmailVerification,
    newPassword: string,
    isCurrent: () => boolean,
  ): Promise<boolean> {
    const ticket = currentTicket()
    try {
      await write((csrf) => {
        if (!isCurrent()) throw new SessionStaleError()
        return apiFetch<void>('/auth/email/reset-password', {
          method: 'POST',
          body: { ...proof, new_password: newPassword },
          csrf,
          notifyUnauthorized: false,
        })
      }, { ticket })
    } catch (error) {
      if (error instanceof SessionStaleError || !ticketValid(ticket) || !isCurrent()) return false
      throw error
    }
    if (!ticketValid(ticket)) return false
    expireSession()
    announceSessionChange()
    return true
  }

  async function updateProfile(body: authApi.UpdateMeRequest): Promise<MeResponse | null> {
    const ticket = currentTicket()
    try {
      const resp = await write(
        (csrf) =>
          apiFetch<MeResponse>('/users/me', {
            method: 'PATCH',
            body,
            csrf,
            notifyUnauthorized: false,
          }),
        { ticket },
      )
      if (!ticketValid(ticket)) return null
      user.value = resp.user
      return resp
    } catch (error) {
      if (error instanceof SessionStaleError) return null
      if (isAuthExpiry(error)) {
        if (ticketValid(ticket)) expireSession()
        return null
      }
      throw error
    }
  }

  function updateNickname(nickname: string): Promise<MeResponse | null> {
    return updateProfile({ nickname })
  }

  return {
    user,
    csrfToken,
    sessionStatus,
    sessionGeneration,
    isAuthenticated,
    isAdmin,
    ensureCsrf,
    write,
    initSession,
    refreshSession,
    syncExternalSession,
    login,
    register,
    logout,
    changePassword,
    resetPassword,
    resetEmailPassword,
    updateProfile,
    updateNickname,
    expireSession,
  }
})
