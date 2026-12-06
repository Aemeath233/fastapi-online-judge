// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'

import { watchSubmissionProgress } from './submissionProgress'

class FakeSource extends EventTarget {
  static instance: FakeSource
  readonly close = vi.fn()
  constructor(readonly url: string) {
    super()
    FakeSource.instance = this
  }
  update(data: object) {
    this.dispatchEvent(new MessageEvent('progress', { data: JSON.stringify(data) }))
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('accepts valid progress and checks the authoritative detail once at terminal state', () => {
  vi.stubGlobal('EventSource', FakeSource)
  const progress = vi.fn(), fallback = vi.fn()
  watchSubmissionProgress('11', { progress, fallback })
  const stream = FakeSource.instance
  expect(stream.url).toBe('/api/v1/submissions/11/stream')
  stream.update({ state: 'RUNNING', generation: 1, completed: 2, total: 5 })
  expect(progress.mock.calls[0]?.[0].completed).toBe(2)
  stream.update({ state: 'FINISHED' })
  stream.dispatchEvent(new Event('error'))
  expect(stream.close).toHaveBeenCalledOnce()
  expect(fallback).toHaveBeenCalledOnce()
})

it('falls back if no event is delivered and ignores late messages', () => {
  vi.useFakeTimers()
  vi.stubGlobal('EventSource', FakeSource)
  const progress = vi.fn(), fallback = vi.fn()
  watchSubmissionProgress('12', { progress, fallback })
  vi.advanceTimersByTime(3000)
  FakeSource.instance.update({ state: 'RUNNING', generation: 1, completed: 2, total: 3 })
  expect(progress).not.toHaveBeenCalled()
  expect(fallback).toHaveBeenCalledOnce()
})

it('subsequent events cannot update an abandoned page', () => {
  vi.stubGlobal('EventSource', FakeSource)
  const progress = vi.fn(), fallback = vi.fn()
  const stop = watchSubmissionProgress('13', { progress, fallback })
  stop()
  FakeSource.instance.dispatchEvent(new Event('error'))
  FakeSource.instance.update({ state: 'RUNNING', generation: 1, completed: 2, total: 3 })
  expect(fallback).not.toHaveBeenCalled()
  expect(progress).not.toHaveBeenCalled()
})
