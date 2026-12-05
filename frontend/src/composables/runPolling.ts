/** 评测轮询：2s 起步，60s 后降为 5s；代号隔离迟到响应，终态/隐藏/卸载收敛（A5/A5R）。 */

import { ref } from 'vue'

import { ApiError } from '@/api/http'

export function isSubmissionTerminal(result: { state: string; current_run?: { state: string } }): boolean {
  return (result.current_run?.state ?? result.state) === 'FINISHED'
}

export function isResultAccessError(error: unknown): error is ApiError {
  return error instanceof ApiError && [401, 403, 404, 410].includes(error.status)
}

export interface PollingOptions<T> {
  fetcher: (signal: AbortSignal) => Promise<T>
  isTerminal: (value: T) => boolean
  onData?: (value: T) => void
  onError?: (error: unknown, willRetry: boolean) => void
  fastMs?: number
  slowMs?: number
  slowAfterMs?: number
}

export function useRunPolling<T>(options: PollingOptions<T>) {
  const polling = ref(false)
  let timer: ReturnType<typeof setTimeout> | null = null
  let startedAt = 0
  let consecutiveErrors = 0
  let disposed = false
  let generation = 0
  // 当前代最多一个在途请求；旧代的在途请求不阻塞新代，但其结果会被代号检查丢弃
  let inFlightGeneration: number | null = null
  let controller: AbortController | null = null

  const fastMs = options.fastMs ?? 2000
  const slowMs = options.slowMs ?? 5000
  const slowAfterMs = options.slowAfterMs ?? 60000

  function clearTimer(): void {
    if (timer !== null) {
      clearTimeout(timer)
      timer = null
    }
  }

  function schedule(myGeneration: number): void {
    if (disposed || !polling.value || myGeneration !== generation || timer !== null) return
    const delay = Date.now() - startedAt >= slowAfterMs ? slowMs : fastMs
    timer = setTimeout(() => {
      timer = null
      void tick()
    }, delay)
  }

  async function tick(): Promise<void> {
    if (disposed || !polling.value) return
    if (typeof document !== 'undefined' && document.hidden) return
    const myGeneration = generation
    if (inFlightGeneration === myGeneration) return
    inFlightGeneration = myGeneration
    const request = new AbortController()
    controller = request
    try {
      const value = await options.fetcher(request.signal)
      // 旧代/已停止/已卸载：成功响应也失去写入资格
      if (disposed || !polling.value || myGeneration !== generation) return
      consecutiveErrors = 0
      options.onData?.(value)
      if (options.isTerminal(value)) {
        stop()
        return
      }
    } catch (error) {
      if (disposed || !polling.value || myGeneration !== generation) return
      const willRetry = !isResultAccessError(error) && ++consecutiveErrors < 3
      if (!willRetry) stop()
      options.onError?.(error, willRetry)
    } finally {
      if (controller === request) controller = null
      if (inFlightGeneration === myGeneration) inFlightGeneration = null
      if (!disposed && polling.value && myGeneration === generation) {
        schedule(myGeneration)
      }
    }
  }

  function start(): void {
    stop()
    disposed = false
    generation += 1
    addVisibilityListener()
    polling.value = true
    startedAt = Date.now()
    consecutiveErrors = 0
    void tick()
  }

  function stop(): void {
    generation += 1
    polling.value = false
    clearTimer()
    controller?.abort()
    controller = null
  }

  function onVisibility(): void {
    if (typeof document === 'undefined') return
    if (document.hidden) {
      clearTimer()
    } else if (
      polling.value &&
      timer === null &&
      inFlightGeneration !== generation
    ) {
      void tick()
    }
  }

  let listening = false

  function addVisibilityListener(): void {
    if (listening || typeof document === 'undefined') return
    document.addEventListener('visibilitychange', onVisibility)
    listening = true
  }

  function removeVisibilityListener(): void {
    if (!listening || typeof document === 'undefined') return
    document.removeEventListener('visibilitychange', onVisibility)
    listening = false
  }

  addVisibilityListener()

  function dispose(): void {
    stop()
    disposed = true
    removeVisibilityListener()
  }

  return { start, stop, dispose, polling }
}
