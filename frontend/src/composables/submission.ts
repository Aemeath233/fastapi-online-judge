/** 提交幂等键：网络重试复用同一键；请求内容变化后才生成新键（A5）。 */

import { ApiError } from '../api/http'

export function newIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

export class IdempotentSubmitter {
  private key: string | null = null
  private signature = ''

  keyFor(payload: unknown): string {
    const signature = JSON.stringify(payload)
    if (this.key === null || signature !== this.signature) {
      this.key = newIdempotencyKey()
      this.signature = signature
    }
    return this.key
  }

  reset(): void {
    this.key = null
    this.signature = ''
  }
}

/** 网络层失败（无服务端响应）才重试；4xx/5xx 业务响应不重试。 */
export function isNetworkFailure(error: unknown): boolean {
  if (error instanceof ApiError) return false
  if (error instanceof TypeError) return true
  return typeof DOMException !== 'undefined' && error instanceof DOMException && error.name === 'AbortError'
}

export async function submitWithRetry<P, T>(
  submitter: IdempotentSubmitter,
  payload: P,
  send: (payload: P, key: string) => Promise<T>,
): Promise<T> {
  const key = submitter.keyFor(payload)
  try {
    return await send(payload, key)
  } catch (error) {
    if (!isNetworkFailure(error)) throw error
    return await send(payload, key)
  }
}
