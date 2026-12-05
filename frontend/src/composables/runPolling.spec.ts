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

  it('旧代 FINISHED 不污染新代，新轮询继续', async () => {
    vi.useFakeTimers()
    let resolveOld: (value: { state: string }) => void = () => {}
    const fetcher = vi
      .fn()
      .mockImplementationOnce(() => new Promise((resolve) => (resolveOld = resolve)))
      .mockImplementation(async () => ({ state: 'RUNNING' }))
    const data = vi.fn()
    const poll = useRunPolling({
      fetcher,
      isTerminal: (value) => value.state === 'FINISHED',
      onData: data,
    })
    poll.start()
    await flush() // 旧代在途
    poll.dispose()
    poll.start()
    await flush() // 新代 RUNNING
    expect(fetcher).toHaveBeenCalledTimes(2)
    expect(poll.polling.value).toBe(true)

    resolveOld({ state: 'FINISHED' })
    await flush()
    expect(poll.polling.value).toBe(true)
    expect(data).not.toHaveBeenCalledWith({ state: 'FINISHED' })
    await vi.advanceTimersByTimeAsync(2000)
    expect(fetcher).toHaveBeenCalledTimes(3)
    poll.dispose()
  })

  it('旧代错误与 401 不影响新代', async () => {
    vi.useFakeTimers()
    let rejectOld: (error: unknown) => void = () => {}
    const fetcher = vi
      .fn()
      .mockImplementationOnce(() => new Promise((_resolve, reject) => (rejectOld = reject)))
      .mockImplementation(async () => ({ state: 'RUNNING' }))
    const onError = vi.fn()
    const poll = useRunPolling<{ state: string }>({
      fetcher,
      isTerminal: (value) => value.state === 'FINISHED',
      onError,
    })
    poll.start()
    await flush()
    poll.dispose()
    poll.start()
    await flush()
    rejectOld(Object.assign(new Error('old 401'), { code: 'AUTH_REQUIRED' }))
    await flush()
    expect(onError).not.toHaveBeenCalled()
    expect(poll.polling.value).toBe(true)
    poll.dispose()
  })

  it('连续三次错误后停止轮询，手动重试可重新开始', async () => {
    vi.useFakeTimers()
    const onError = vi.fn()
    const fetcher = vi.fn(async () => {
      throw Object.assign(new Error('401'), { code: 'AUTH_REQUIRED' })
    })
    const poll = useRunPolling<{ state: string }>({
      fetcher,
      isTerminal: (value) => value.state === 'FINISHED',
      onError,
    })
    poll.start()
    await flush()
    expect(onError).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(5000)
    expect(fetcher).toHaveBeenCalledTimes(3)
    expect(poll.polling.value).toBe(false)
    await vi.advanceTimersByTimeAsync(30_000)
    expect(fetcher).toHaveBeenCalledTimes(3)
    poll.start()
    await vi.advanceTimersByTimeAsync(0)
    expect(fetcher).toHaveBeenCalledTimes(4)
    expect(poll.polling.value).toBe(true)
    poll.dispose()
  })

  it('60 秒后降频为 5 秒', async () => {
    vi.useFakeTimers()
    const fetcher = vi.fn(async () => ({ state: 'RUNNING' }))
    const poll = useRunPolling({
      fetcher,
      isTerminal: (value) => value.state === 'FINISHED',
      fastMs: 2000,
      slowMs: 5000,
      slowAfterMs: 60_000,
    })
    poll.start()
    await flush()
    expect(fetcher).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(60_000)
    expect(fetcher).toHaveBeenCalledTimes(31)
    await vi.advanceTimersByTimeAsync(4000)
    expect(fetcher).toHaveBeenCalledTimes(31)
    await vi.advanceTimersByTimeAsync(1000)
    expect(fetcher).toHaveBeenCalledTimes(32)
    poll.dispose()
  })

  it('同代在途请求期间隐藏/可见不并行、不累积定时器', async () => {
    vi.useFakeTimers()
    let resolveFetch: (value: { state: string }) => void = () => {}
    const fetcher = vi.fn(
      () => new Promise<{ state: string }>((resolve) => (resolveFetch = resolve)),
    )
    const poll = useRunPolling({
      fetcher,
      isTerminal: (value) => value.state === 'FINISHED',
    })
    poll.start()
    await flush()
    expect(fetcher).toHaveBeenCalledTimes(1)

    for (let index = 0; index < 3; index += 1) {
      Object.defineProperty(document, 'hidden', { configurable: true, value: true })
      document.dispatchEvent(new Event('visibilitychange'))
      Object.defineProperty(document, 'hidden', { configurable: true, value: false })
      document.dispatchEvent(new Event('visibilitychange'))
      await flush()
    }
    expect(fetcher).toHaveBeenCalledTimes(1)

    resolveFetch({ state: 'RUNNING' })
    await flush()
    expect(fetcher).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(2000)
    expect(fetcher).toHaveBeenCalledTimes(2)
    poll.dispose()
  })

  it('主动停止后清理定时器与监听器', async () => {
    vi.useFakeTimers()
    const fetcher = vi.fn(async () => ({ state: 'RUNNING' }))
    const poll = useRunPolling({
      fetcher,
      isTerminal: (value) => value.state === 'FINISHED',
    })
    poll.start()
    await flush()
    poll.stop()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(fetcher).toHaveBeenCalledTimes(1)
    poll.dispose()
  })
})
