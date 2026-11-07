// @vitest-environment jsdom
/** 轮询收敛：终态停止、隐藏暂停、可见恢复、卸载释放。 */

import { afterEach, describe, expect, it, vi } from 'vitest'

import { useRunPolling } from '@/composables/runPolling'

async function flush(): Promise<void> {
  await Promise.resolve()
  await Promise.resolve()
}

afterEach(() => {
  vi.useRealTimers()
  Object.defineProperty(document, 'hidden', { configurable: true, value: false })
})

describe('useRunPolling', () => {
  it('终态后停止且不再请求', async () => {
    vi.useFakeTimers()
    const fetcher = vi.fn(async () => ({ state: 'FINISHED' }))
    const poll = useRunPolling({
      fetcher,
      isTerminal: (value) => value.state === 'FINISHED',
    })
    poll.start()
    await flush()
    expect(fetcher).toHaveBeenCalledTimes(1)
    expect(poll.polling.value).toBe(false)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(fetcher).toHaveBeenCalledTimes(1)
    poll.dispose()
  })

  it('未终态按 2 秒继续轮询', async () => {
    vi.useFakeTimers()
    const fetcher = vi.fn(async () => ({ state: 'RUNNING' }))
    const poll = useRunPolling({
      fetcher,
      isTerminal: (value) => value.state === 'FINISHED',
    })
    poll.start()
    await flush()
    expect(fetcher).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(2000)
    expect(fetcher).toHaveBeenCalledTimes(2)
    poll.dispose()
  })

  it('页面隐藏时暂停，可见后立即恢复', async () => {
    vi.useFakeTimers()
    const fetcher = vi.fn(async () => ({ state: 'RUNNING' }))
    const poll = useRunPolling({
      fetcher,
      isTerminal: (value) => value.state === 'FINISHED',
    })
    Object.defineProperty(document, 'hidden', { configurable: true, value: true })
    poll.start()
    await flush()
    expect(fetcher).toHaveBeenCalledTimes(0)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(fetcher).toHaveBeenCalledTimes(0)

    Object.defineProperty(document, 'hidden', { configurable: true, value: false })
    document.dispatchEvent(new Event('visibilitychange'))
    await flush()
    expect(fetcher).toHaveBeenCalledTimes(1)
    poll.dispose()
  })
})
