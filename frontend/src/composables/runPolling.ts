/** 评测轮询：2s 起步，30s 后降为 5s；终态停止，页面隐藏暂停，卸载释放（A5）。 */

import { ref } from 'vue'

export interface PollingOptions<T> {
  fetcher: () => Promise<T>
  isTerminal: (value: T) => boolean
  onData?: (value: T) => void
  onError?: (error: unknown) => void
  fastMs?: number
  slowMs?: number
  slowAfterMs?: number
}

export function useRunPolling<T>(options: PollingOptions<T>) {
  const polling = ref(false)
  let timer: ReturnType<typeof setTimeout> | null = null
  let startedAt = 0
  let disposed = false

  const fastMs = options.fastMs ?? 2000
  const slowMs = options.slowMs ?? 5000
  const slowAfterMs = options.slowAfterMs ?? 30000

  function clearTimer(): void {
    if (timer !== null) {
      clearTimeout(timer)
      timer = null
    }
  }

  function schedule(): void {
    if (disposed || !polling.value) return
    const delay = Date.now() - startedAt >= slowAfterMs ? slowMs : fastMs
    timer = setTimeout(() => {
      timer = null
      void tick()
    }, delay)
  }

  async function tick(): Promise<void> {
    if (disposed || !polling.value) return
    if (typeof document !== 'undefined' && document.hidden) {
      return
    }
    try {
      const value = await options.fetcher()
      if (disposed || !polling.value) return
      options.onData?.(value)
      if (options.isTerminal(value)) {
        stop()
        return
      }
    } catch (error) {
      options.onError?.(error)
    }
    schedule()
  }

  function start(): void {
    stop()
    disposed = false
    addVisibilityListener()
    polling.value = true
    startedAt = Date.now()
    void tick()
  }

  function stop(): void {
    polling.value = false
    clearTimer()
  }

  function onVisibility(): void {
    if (typeof document === 'undefined') return
    if (document.hidden) {
      clearTimer()
    } else if (polling.value && timer === null) {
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
