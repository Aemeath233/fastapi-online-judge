export interface SubmissionProgress {
  state: 'QUEUED' | 'COMPILING' | 'RUNNING'
  generation: number
  completed: number
  total: number
}

export function watchSubmissionProgress(
  id: string,
  handlers: {
    progress: (data: SubmissionProgress) => void
    fallback: () => void
  },
): () => void {
  let source: EventSource
  let stopped = false
  let startup: ReturnType<typeof setTimeout> | undefined

  function close() {
    if (stopped) return
    stopped = true
    clearTimeout(startup)
    source?.close()
  }
  function fallback() {
    if (stopped) return
    close()
    handlers.fallback()
  }
  try {
    source = new EventSource(`/api/v1/submissions/${encodeURIComponent(id)}/stream`)
    startup = setTimeout(fallback, 2500)
    source.addEventListener('error', fallback)
    source.addEventListener('progress', (event: MessageEvent) => {
      if (stopped) return
      try {
        const data = JSON.parse(event.data)
        if (data.state === 'FINISHED') {
          fallback() // fetch the authoritative verdict and final metrics
          return
        }
        if (
          ['QUEUED', 'COMPILING', 'RUNNING'].includes(data.state) &&
          [data.generation, data.completed, data.total].every(Number.isSafeInteger) &&
          data.generation >= 1 && data.completed >= 0 && data.completed <= data.total
        ) {
          clearTimeout(startup)
          handlers.progress(data)
        }
      } catch {
        fallback()
      }
    })
  } catch {
    fallback()
  }
  return close
}
