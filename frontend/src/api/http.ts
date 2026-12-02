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
  cache?: RequestCache
  headers?: Record<string, string>
  /**
   * 默认通知全局会话处理器；false 由调用方处理，函数在收到 401 时校验请求归属。
   */
  notifyUnauthorized?: boolean | (() => boolean)
}

export type UnauthorizedOptions = Pick<RequestOptions, 'notifyUnauthorized' | 'signal'>

type UnauthorizedHandler = (error: ApiError) => void
let unauthorizedHandler: UnauthorizedHandler | null = null
let sessionGeneration: (() => number) | undefined

export function setUnauthorizedHandler(
  handler: UnauthorizedHandler | null,
  generation?: () => number,
): void {
  unauthorizedHandler = handler
  sessionGeneration = generation
}

const API_BASE = '/api/v1'

/** 统一解析错误信封（apiFetch / apiUpload 共用）。 */
async function parseResponse<T>(
  response: Response,
  notifyUnauthorized: RequestOptions['notifyUnauthorized'] = true,
): Promise<T> {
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
    if (response.status === 401) {
      const shouldNotify =
        typeof notifyUnauthorized === 'function' ? notifyUnauthorized() : notifyUnauthorized
      if (shouldNotify) unauthorizedHandler?.(error)
    }
    throw error
  }

  if (data === null) {
    throw new ApiError({
      code: 'INVALID_RESPONSE',
      message: '服务器返回的数据格式有误，请稍后重试',
      request_id: response.headers.get('X-Request-Id'),
    }, response.status)
  }
  return data as T
}

async function request<T>(
  url: URL,
  init: RequestInit,
  options: UnauthorizedOptions,
  timeoutMs: number,
): Promise<T> {
  const generation = sessionGeneration?.()
  const controller = new AbortController()
  const abort = () => controller.abort(options.signal?.reason)
  if (options.signal?.aborted) abort()
  else options.signal?.addEventListener('abort', abort, { once: true })
  const timeout = new ApiError({
    code: 'REQUEST_TIMEOUT',
    message: init.method === 'GET'
      ? '读取超时，请稍后重试'
      : '暂未收到操作结果，请先核对操作状态。',
  }, 0)
  const timer = setTimeout(() => controller.abort(timeout), timeoutMs)
  try {
    const response = await fetch(url.toString(), {
      ...init,
      credentials: 'include',
      signal: controller.signal,
    })
    return await parseResponse<T>(response, () =>
      !controller.signal.aborted &&
      generation === sessionGeneration?.() &&
      (typeof options.notifyUnauthorized === 'function'
        ? options.notifyUnauthorized()
        : options.notifyUnauthorized !== false),
    )
  } catch (error) {
    if (controller.signal.reason === timeout) throw timeout
    throw error
  } finally {
    clearTimeout(timer)
    options.signal?.removeEventListener('abort', abort)
  }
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

  return request<T>(url, {
    method,
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    cache: options.cache,
  }, options, method === 'GET' ? 15000 : 65000)
}

/**
 * multipart 上传（不显式设置 Content-Type，由浏览器补 boundary）；
 * 写请求同样携带 CSRF 与同源凭据。
 */
export async function apiUpload<T>(
  path: string,
  formData: FormData,
  csrf: string | null,
  options: UnauthorizedOptions = {},
): Promise<T> {
  const url = new URL(API_BASE + path, window.location.origin)
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (csrf) headers['X-CSRF-Token'] = csrf

  return request<T>(url, {
    method: 'POST',
    headers,
    body: formData,
  }, options, 180000)
}
