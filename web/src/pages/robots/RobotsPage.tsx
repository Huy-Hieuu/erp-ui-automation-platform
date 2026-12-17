import { useState } from 'react'
import { api, type JobStatus, type RobotPool } from '../../api'
import { ErrorBanner } from '../../components/States'
import { usePolling } from '../../lib/hooks'
import { JOB_STATUS_META } from '../../lib/meta'
import { JobsTable } from './JobsTable'
import { Swimlanes } from './Swimlanes'
import { WorkerCard, WorkerCardSkeleton } from './WorkerCard'
import './robots.css'

const LIVE_MS = 1500
const IDLE_MS = 4000
const COUNTERS: JobStatus[] = ['queued', 'running', 'failed', 'dead']

export function RobotsPage() {
  const { data, error, reload } = usePolling(
    'robots',
    (signal) => api.robots(signal),
    (pool: RobotPool) => (pool.workers.some((worker) => worker.busy) || pool.stats.queued > 0 ? LIVE_MS : IDLE_MS),
  )
  const [focus, setFocus] = useState<number | null>(null)

  return (
    <div className="page robots-page">
      <header className="page-header">
        <div>
          <h1 className="page-title">Robot operations</h1>
          <p className="page-subtitle">
            Playwright workers type each application into the legacy ERP, read it back and check every field. Busy pages,
            timeouts and expired sessions are handled on the spot.
          </p>
        </div>
        <dl className="job-counters" aria-label="Jobs by status">
          {COUNTERS.map((status) => {
            const value = data?.stats[status] ?? 0
            return (
              <div key={status} className="job-counter" data-status={status} data-zero={value === 0}>
                <dt>{JOB_STATUS_META[status].label}</dt>
                <dd className="num">{data ? value : '-'}</dd>
              </div>
            )
          })}
        </dl>
      </header>

      {error && <ErrorBanner error={error} onRetry={reload} />}

      <section aria-labelledby="workers-title" className="workers-section">
        <h2 id="workers-title" className="visually-hidden">
          Workers
        </h2>
        <div className="workers">
          {data
            ? data.workers.map((worker) => <WorkerCard key={worker.name} worker={worker} />)
            : Array.from({ length: 4 }, (_, index) => <WorkerCardSkeleton key={index} />)}
        </div>
        {data && data.workers.length === 0 && (
          <p className="workers-empty">No robot has checked in yet. Start the stack with <code>make up</code>.</p>
        )}
      </section>

      {data && <Swimlanes pool={data} focusJob={focus} onFocusJob={setFocus} />}

      <JobsTable focusJob={focus} />
    </div>
  )
}
