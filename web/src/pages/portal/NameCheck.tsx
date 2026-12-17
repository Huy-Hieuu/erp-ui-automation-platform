import { api, type NameCheckRequest } from '../../api'
import { RuleList, worstSeverity } from '../../components/RuleResults'
import { useDebouncedValue, usePolling } from '../../lib/hooks'

const DEBOUNCE_MS = 450

const VERDICT = {
  pass: 'This name looks good',
  warn: 'This name may need changes',
  fail: 'This name cannot be registered as entered',
} as const

/** Live name check; mounted only once an English name has been typed. */
export function NameCheck({ request }: { request: NameCheckRequest }) {
  const requestKey = JSON.stringify(request)
  const settledKey = useDebouncedValue(requestKey, DEBOUNCE_MS)
  const { data, error } = usePolling(
    settledKey,
    (signal) => api.checkName(JSON.parse(settledKey) as NameCheckRequest, signal),
    null,
    true,
  )
  const checking = settledKey !== requestKey || (data === undefined && error === undefined)
  const worst = data ? worstSeverity(data.results) : null

  return (
    <div className="name-check" aria-live="polite" data-severity={checking ? 'checking' : (worst ?? 'pass')}>
      <div className="name-check-head">
        {checking ? (
          <>
            <span className="spinner" />
            Checking name availability...
          </>
        ) : error ? (
          <span className="field-error">Name check unavailable: {error.message}</span>
        ) : (
          <strong>{VERDICT[worst ?? 'pass']}</strong>
        )}
      </div>
      {data && data.results.length > 0 && <RuleList results={data.results} />}
    </div>
  )
}
