import { useState } from 'react'
import { Link } from 'react-router'
import { api, type JobListItem, type JobStatus } from '../api'
import { JobStatusChip } from '../components/Chip'
import { Icon } from '../components/Icon'
import { RelativeTime } from '../components/RelativeTime'
import { EmptyState, ErrorBanner, SkeletonRows } from '../components/States'
import { usePolling } from '../lib/hooks'
import { JOB_KIND_LABEL, JOB_STATUS_META } from '../lib/meta'
import './RobotsPage.css'

const REFRESH_MS = 3000
const JOB_LIMIT = 50
const STAT_ORDER: JobStatus[] = ['queued', 'running', 'succeeded', 'failed', 'dead']
const STAT_HINT: Record<JobStatus, string> = {
  queued: 'Waiting for a free robot',
  running: 'Driving the ERP screens now',
  succeeded: 'Entered and verified',
  failed: 'Rejected by the ERP, needs a fix',
  dead: 'Out of attempts, needs a human',
}

export function RobotsPage() {
  const { data, error, loading, reload } = usePolling('jobs', (signal) => api.listJobs(JOB_LIMIT, signal), REFRESH_MS)
  const [retrying, setRetrying] = useState<Partial<Record<number, true>>>({})
  const [retryError, setRetryError] = useState<string | null>(null)

  const retry = async (job: JobListItem) => {
    setRetryError(null)
    setRetrying((current) => ({ ...current, [job.id]: true }))
    try {
      await api.retryJob(job.id)
      reload()
    } catch (cause) {
      setRetryError(`Retry of job #${job.id} failed: ${cause instanceof Error ? cause.message : String(cause)}`)
    } finally {
      setRetrying((current) => {
        const next = { ...current }
        delete next[job.id]
        return next
      })
    }
  }

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1 className="page-title">Robot operations</h1>
          <p className="page-subtitle">
            Jobs that drive the legacy ERP through its screens. Transient errors retry with backoff; failed and
            dead jobs wait for a manual retry.
          </p>
        </div>
      </header>

      {error && <ErrorBanner error={error} onRetry={reload} />}
      {retryError && <ErrorBanner error={new Error(retryError)} />}

      <div className="stat-grid">
        {STAT_ORDER.map((status) => (
          <div key={status} className="stat card" data-status={status}>
            <div className="stat-label">
              <span className="stat-dot" aria-hidden="true" />
              {JOB_STATUS_META[status].label}
            </div>
            <div className="stat-value">{data ? (data.stats[status] ?? 0) : <span className="skeleton stat-skeleton" />}</div>
            <div className="stat-hint">{STAT_HINT[status]}</div>
          </div>
        ))}
      </div>

      <div className="card">
        <header className="card-header">
          <h2 className="card-title">
            <Icon name="bot" />
            Recent jobs
          </h2>
          <span className="card-meta">Latest {JOB_LIMIT}, refreshes every {REFRESH_MS / 1000}s</span>
        </header>
        <div className="table-wrap">
          <table className="table jobs-table">
            <thead>
              <tr>
                <th>Job</th>
                <th>Kind</th>
                <th>Application</th>
                <th>Status</th>
                <th>Attempts</th>
                <th>Locked by</th>
                <th>Last error</th>
                <th>Created</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {loading && <SkeletonRows rows={5} columns={9} />}
              {data?.items.map((job) => (
                <tr key={job.id}>
                  <td className="mono subtle">#{job.id}</td>
                  <td className="jobs-kind">{JOB_KIND_LABEL[job.kind] ?? job.kind}</td>
                  <td>
                    <Link to={`/applications/${job.application_id}`} className="mono">
                      {job.reference}
                    </Link>
                  </td>
                  <td>
                    <JobStatusChip status={job.status} />
                  </td>
                  <td className="jobs-attempts">{job.attempts}</td>
                  <td>{job.locked_by ? <span className="jobs-worker mono">{job.locked_by}</span> : <span className="subtle">-</span>}</td>
                  <td className="jobs-error">
                    {job.last_error ? (
                      <span className="mono" title={job.last_error}>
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
              ))}
            </tbody>
          </table>
        </div>
        {data && data.items.length === 0 && (
          <EmptyState icon="bot" title="No robot jobs yet">
            Jobs appear when an application is submitted or a registrar records a decision.
          </EmptyState>
        )}
      </div>
    </div>
  )
}
