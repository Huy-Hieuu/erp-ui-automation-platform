import { useCallback, useEffect, useEffectEvent, useState } from 'react'

export interface Resource<T> {
  data: T | undefined
  error: Error | undefined
  loading: boolean
  reload: () => void
}

interface Snapshot<T> {
  key: string
  data?: T
  error?: Error
}

/** Fixed delay, no polling (null), or a delay chosen from the latest response. */
export type PollInterval<T> = number | null | ((data: T) => number | null)

const ERROR_RETRY_MS = 5000

/**
 * Loads `key` and keeps reloading it on a timer that starts after each
 * response settles, so slow responses never stack up. With `keepPrevious`
 * the last data stays visible while a new key loads, which avoids flicker
 * while a search query or filter changes.
 */
export function usePolling<T>(
  key: string,
  load: (signal: AbortSignal) => Promise<T>,
  interval: PollInterval<T>,
  keepPrevious = false,
): Resource<T> {
  const [snapshot, setSnapshot] = useState<Snapshot<T>>({ key })
  const [generation, setGeneration] = useState(0)
  const fetchLatest = useEffectEvent((signal: AbortSignal) => load(signal))
  const delayAfter = useEffectEvent((data: T | undefined): number | null => {
    if (typeof interval !== 'function') return interval
    return data === undefined ? ERROR_RETRY_MS : interval(data)
  })

  useEffect(() => {
    const controller = new AbortController()
    let timer: number | undefined

    const run = async () => {
      let data: T | undefined
      try {
        data = await fetchLatest(controller.signal)
        if (controller.signal.aborted) return
        setSnapshot({ key, data })
      } catch (cause) {
        if (controller.signal.aborted) return
        const error = cause instanceof Error ? cause : new Error(String(cause))
        // Keep showing the last good data for this key next to the error.
        setSnapshot((previous) => ({ key, data: previous.key === key ? previous.data : undefined, error }))
      }
      const delay = delayAfter(data)
      if (delay !== null) timer = window.setTimeout(run, delay)
    }

    void run()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [key, generation])

  const reload = useCallback(() => setGeneration((value) => value + 1), [])
  const current = snapshot.key === key
  const data = current || keepPrevious ? snapshot.data : undefined
  const error = current ? snapshot.error : undefined
  return { data, error, loading: data === undefined && error === undefined, reload }
}

export function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delayMs)
    return () => window.clearTimeout(timer)
  }, [value, delayMs])
  return debounced
}
