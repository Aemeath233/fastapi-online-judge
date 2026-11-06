/** 统一 HTTP 客户端：同源 Cookie、错误信封、401 通知（API_CONTRACT §1.6）。 */

export interface ApiErrorBody {
  code: string
  message: string
  details?: unknown
  request_id?: string | null
}

export class ApiError extends Error {
  readonly code: string
  readonly status: number
  readonly details: unknown
  readonly requestId: string | null

  constructor(body: ApiErrorBody, status: number) {
    super(body.message)
    this.name = 'ApiError'
    this.code = body.code
    this.status = status
    this.details = body.details ?? null
    this.requestId = body.request_id ?? null
  }
}

export type HttpMethod = 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'

export interface RequestOptions {
  method?: HttpMethod
  body?: unknown
  query?: Record<string, string | number | undefined>
  /** 非安全方法必须携带的 CSRF 令牌 */
  csrf?: string | null
  signal?: AbortSignal
}

type UnauthorizedHandler = (error: ApiError) => void
let unauthorizedHandler: UnauthorizedHandler | null = null

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler
}

const API_BASE = '/api/v1'

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? 'GET'
  const url = new URL(API_BASE + path, window.location.origin)
  if (options.query) {
    for (const [key, value] of Object.entries(options.query)) {
      if (value !== undefined) url.searchParams.set(key, String(value))
    }
  }

  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (method !== 'GET' && options.csrf) headers['X-CSRF-Token'] = options.csrf

  const response = await fetch(url.toString(), {
    method,
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    credentials: 'include',
    signal: options.signal,
  })

  if (response.status === 204) return undefined as T

  const text = await response.text()
  let data: unknown = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = null
    }
  }

  if (!response.ok) {
    const body: ApiErrorBody =
      data && typeof data === 'object' && 'code' in data
        ? (data as ApiErrorBody)
        : { code: 'INTERNAL_ERROR', message: '请求失败', details: null, request_id: null }
    const error = new ApiError(body, response.status)
    if (response.status === 401) unauthorizedHandler?.(error)
    throw error
  }

  return data as T
}
