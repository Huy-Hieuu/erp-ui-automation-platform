import { useState } from 'react'
import { Link } from 'react-router'
import { api, type JobListItem } from '../../api'
import { JobStatusChip } from '../../components/Chip'
import { Icon } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'
import { EmptyState, ErrorBanner, SkeletonRows } from '../../components/States'
import { formatDuration } from '../../lib/format'
import { usePolling } from '../../lib/hooks'
import { JOB_KIND_LABEL } from '../../lib/meta'

const REFRESH_MS = 3000
const JOB_LIMIT = 20

export function JobsTable({ focusJob }: { focusJob: number | null }) {
  const { data, error, loading, reload } = usePolling('jobs', (signal) => api.listJobs(JOB_LIMIT, signal), REFRESH_MS)
  const [retrying, setRetrying] = useState<Partial<Record<number, true>>>({})
  const [retryError, setRetryError] = useState<Error | null>(null)

  const retry = async (job: JobListItem) => {
    setRetryError(null)
    setRetrying((current) => ({ ...current, [job.id]: true }))
    try {
      await api.retryJob(job.id)
      reload()
    } catch (cause) {
      setRetryError(new Error(`Retry of job ${job.id} failed: ${cause instanceof Error ? cause.message : String(cause)}`))
    } finally {
      setRetrying((current) => {
        const next = { ...current }
        delete next[job.id]
        return next
      })
    }
  }

  return (
    <section className="card jobs-card" aria-labelledby="jobs-title">
      <header className="card-header">
        <h2 id="jobs-title" className="card-title">
          <Icon name="list" />
          Recent jobs
        </h2>
        <span className="card-meta">
          Transient errors retry with backoff. Failed and dead jobs wait for a person.
        </span>
      </header>
      {(error ?? retryError) && (
        <div className="jobs-errors">
          {error && <ErrorBanner error={error} onRetry={reload} />}
          {retryError && <ErrorBanner error={retryError} />}
        </div>
      )}
      <div className="table-wrap">
        <table className="table jobs-table">
          <thead>
            <tr>
              <th className="is-num">Job</th>
              <th>Application</th>
              <th>Task</th>
              <th>Status</th>
              <th className="is-num">Attempts</th>
              <th className="is-num">Took</th>
              <th>Last error</th>
              <th>Created</th>
              <th>
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {loading && <SkeletonRows rows={6} columns={9} />}
            {data?.items.map((job) => {
              const took = job.finished_at ? Date.parse(job.finished_at) - Date.parse(job.created_at) : null
              return (
                <tr key={job.id} className={focusJob === job.id ? 'is-focus' : undefined}>
                  <td className="is-num mono subtle">{job.id}</td>
                  <td>
                    <Link to={`/applications/${job.application_id}`} className="row-link mono">
                      {job.reference}
                    </Link>
                  </td>
                  <td className="jobs-kind">{JOB_KIND_LABEL[job.kind] ?? job.kind}</td>
                  <td>
                    <span className="jobs-status">
                      <JobStatusChip status={job.status} />
                      {job.locked_by && <span className="mono subtle">{job.locked_by}</span>}
                    </span>
                  </td>
                  <td className={job.attempts > 1 ? 'is-num jobs-attempts is-retried' : 'is-num jobs-attempts'}>{job.attempts}</td>
                  <td className="is-num num">{took === null ? <span className="subtle">-</span> : formatDuration(took)}</td>
                  <td className="jobs-error">
                    {job.last_error ? (
                      <span className="truncate" title={job.last_error}>
                        {job.last_error}
                      </span>
                    ) : (
                      <span className="subtle">-</span>
                    )}
                  </td>
                  <td className="jobs-time">
                    <RelativeTime iso={job.created_at} />
                  </td>
                  <td className="jobs-action">
                    {(job.status === 'failed' || job.status === 'dead') && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={retrying[job.id] === true}
                        onClick={() => void retry(job)}
                      >
                        {retrying[job.id] ? <span className="spinner" /> : <Icon name="refresh" size={13} />}
                        Retry
                      </button>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {data && data.items.length === 0 && (
        <EmptyState icon="bot" title="No robot jobs yet">
          Jobs appear when an application is submitted or a registrar records a decision.
        </EmptyState>
      )}
    </section>
  )
}
