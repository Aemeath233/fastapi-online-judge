import { onBeforeUnmount } from 'vue'

/** A new read cancels its predecessor. Identity checks also cover results already buffered by fetch. */
export function useLatestRead() {
  let request: AbortController | undefined

  function cancel(): void {
    request?.abort()
    request = undefined
  }

  function begin(ownsScope: () => boolean = () => true) {
    cancel()
    const currentRequest = new AbortController()
    request = currentRequest
    const current = () => request === currentRequest && !currentRequest.signal.aborted && ownsScope()
    return { current, options: { signal: currentRequest.signal, notifyUnauthorized: current } }
  }

  onBeforeUnmount(cancel)
  return { begin, cancel }
}
