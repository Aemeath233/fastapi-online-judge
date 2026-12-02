// @vitest-environment jsdom
/** A11R：题库列表 401 交页面按请求有效性处理，其他调用保持默认全局处理。 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiFetch, setUnauthorizedHandler } from '@/api/http'
import { listProblems } from '@/api/problems'

const unauthorized = vi.fn()

function errorResponse(status: number, code: string, message: string): Response {
  return new Response(JSON.stringify({ code, message, details: null, request_id: null }), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

beforeEach(() => {
  unauthorized.mockReset()
  setUnauthorizedHandler(unauthorized)
})

afterEach(() => {
  setUnauthorizedHandler(null)
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('题库列表 401 处理（A11R）', () => {
  it('延迟处理：列表 401 抛给调用方，不触发全局处理器', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(errorResponse(401, 'SESSION_EXPIRED', '会话已过期')),
    )

    await expect(
      listProblems({ practice_status: 'solved' }, { notifyUnauthorized: false }),
    ).rejects.toMatchObject({ code: 'SESSION_EXPIRED', status: 401 })
    expect(unauthorized).not.toHaveBeenCalled()
  })

  it('默认列表请求仍触发全局处理器', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(errorResponse(401, 'AUTH_REQUIRED', '请先登录')),
    )

    await expect(listProblems()).rejects.toBeInstanceOf(ApiError)
    expect(unauthorized).toHaveBeenCalledTimes(1)
    expect(unauthorized.mock.calls[0][0]).toMatchObject({ code: 'AUTH_REQUIRED', status: 401 })
  })

  it('其他 API 调用继续使用默认 401 处理', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(errorResponse(401, 'AUTH_REQUIRED', '请先登录')),
    )

    await expect(apiFetch('/users/me')).rejects.toBeInstanceOf(ApiError)
    expect(unauthorized).toHaveBeenCalledTimes(1)
  })

  it('旧会话的全局 401 不影响新会话', async () => {
    let session = 1
    let respond!: (response: Response) => void
    const pending = new Promise<Response>((resolve) => { respond = resolve })
    setUnauthorizedHandler(unauthorized, () => session)
    vi.stubGlobal('fetch', vi.fn().mockReturnValue(pending))
    const request = apiFetch('/users/me')
    session += 1
    respond(errorResponse(401, 'SESSION_EXPIRED', '会话已过期'))
    await expect(request).rejects.toMatchObject({ code: 'SESSION_EXPIRED' })
    expect(unauthorized).not.toHaveBeenCalled()
  })
})

describe('共享 HTTP 协议和请求截止（RC2）', () => {
  it.each(['<html></html>', '{broken', '', 'null'])('拒绝非可用 JSON 响应 %j', async (body) => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(body, {
      status: 200, headers: { 'X-Request-ID': 'fixture-42' },
    })))
    await expect(apiFetch('/problems')).rejects.toMatchObject({
      code: 'INVALID_RESPONSE', requestId: 'fixture-42',
    })
  })

  it('204 保持空响应，合法 JSON 正常返回', async () => {
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(new Response('{"items":[]}')))
    await expect(apiFetch('/auth/logout', { method: 'POST' })).resolves.toBeUndefined()
    await expect(apiFetch('/problems')).resolves.toEqual({ items: [] })
  })

  it('区分超时和页面主动取消', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', vi.fn((_url: string, { signal }: RequestInit) => new Promise((_, reject) => {
      signal?.addEventListener('abort', () => reject(signal.reason), { once: true })
    })))
    const timeout = expect(apiFetch('/problems')).rejects.toMatchObject({ code: 'REQUEST_TIMEOUT' })
    await vi.advanceTimersByTimeAsync(15000)
    await timeout
    const controller = new AbortController()
    const abort = expect(apiFetch('/problems', { signal: controller.signal })).rejects.toMatchObject({
      name: 'AbortError',
    })
    controller.abort()
    await abort
  })
})
