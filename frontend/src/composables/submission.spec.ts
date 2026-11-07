/** 网络重试复用幂等键；内容变化才生成新键；业务错误不重试。 */

import { describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/http'
import { IdempotentSubmitter, submitWithRetry } from '@/composables/submission'

describe('提交幂等键', () => {
  it('网络失败重试复用同一键', async () => {
    const submitter = new IdempotentSubmitter()
    const send = vi
      .fn()
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce({ submission_id: '1' })
    const result = await submitWithRetry(submitter, { a: 1 }, send)
    expect(result).toEqual({ submission_id: '1' })
    expect(send).toHaveBeenCalledTimes(2)
    expect(send.mock.calls[0][1]).toBe(send.mock.calls[1][1])
  })

  it('业务错误不触发重试', async () => {
    const submitter = new IdempotentSubmitter()
    const send = vi.fn().mockRejectedValue(new ApiError({ code: 'RATE_LIMITED', message: '慢点' }, 429))
    await expect(submitWithRetry(submitter, { a: 1 }, send)).rejects.toBeInstanceOf(ApiError)
    expect(send).toHaveBeenCalledTimes(1)
  })

  it('请求内容变化后生成新键，相同内容保持稳定', () => {
    const submitter = new IdempotentSubmitter()
    const first = submitter.keyFor({ a: 1 })
    expect(submitter.keyFor({ a: 1 })).toBe(first)
    const second = submitter.keyFor({ a: 2 })
    expect(second).not.toBe(first)
    expect(submitter.keyFor({ a: 2 })).toBe(second)
  })

  it('reset 后同一内容重新生成键', () => {
    const submitter = new IdempotentSubmitter()
    const first = submitter.keyFor({ a: 1 })
    submitter.reset()
    expect(submitter.keyFor({ a: 1 })).not.toBe(first)
  })
})
