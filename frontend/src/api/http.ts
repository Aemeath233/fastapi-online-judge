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
  query?: Record<string, string | number | Array<string | number> | undefined>
  /** 非安全方法必须携带的 CSRF 令牌 */
  csrf?: string | null
  signal?: AbortSignal
  headers?: Record<string, string>
  /**
   * false：401 不触发全局会话处理器，由调用方按请求有效性决定
   * （A11R 题库列表；默认 true，其他调用保持既有行为）。
   */
  notifyUnauthorized?: boolean
}

type UnauthorizedHandler = (error: ApiError) => void
let unauthorizedHandler: UnauthorizedHandler | null = null

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler
}

const API_BASE = '/api/v1'

/** 统一解析错误信封（apiFetch / apiUpload 共用）。 */
async function parseResponse<T>(response: Response, notifyUnauthorized = true): Promise<T> {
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
    if (response.status === 401 && notifyUnauthorized) unauthorizedHandler?.(error)
    throw error
  }

  return data as T
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? 'GET'
  const url = new URL(API_BASE + path, window.location.origin)
  if (options.query) {
    for (const [key, value] of Object.entries(options.query)) {
      if (value === undefined) continue
      if (Array.isArray(value)) {
        for (const item of value) url.searchParams.append(key, String(item))
      } else {
        url.searchParams.set(key, String(value))
      }
    }
  }

  const headers: Record<string, string> = { Accept: 'application/json', ...(options.headers ?? {}) }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (method !== 'GET' && options.csrf) headers['X-CSRF-Token'] = options.csrf

  const response = await fetch(url.toString(), {
    method,
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    credentials: 'include',
    signal: options.signal,
  })

  return parseResponse<T>(response, options.notifyUnauthorized !== false)
}

/**
 * multipart 上传（不显式设置 Content-Type，由浏览器补 boundary）；
 * 写请求同样携带 CSRF 与同源凭据。
 */
export async function apiUpload<T>(
  path: string,
  formData: FormData,
  csrf: string | null,
): Promise<T> {
  const url = new URL(API_BASE + path, window.location.origin)
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (csrf) headers['X-CSRF-Token'] = csrf

  const response = await fetch(url.toString(), {
    method: 'POST',
    headers,
    body: formData,
    credentials: 'include',
  })

  return parseResponse<T>(response)
}
