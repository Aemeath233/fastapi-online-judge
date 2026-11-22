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
})
