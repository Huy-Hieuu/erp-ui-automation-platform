import { useState } from 'react'
import type { RobotPool, TimelineStep } from '../../api'
import { Legend } from '../../components/Charts'
import { Icon } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'
import { formatDuration } from '../../lib/format'
import { JOB_KIND_LABEL } from '../../lib/meta'
import { stepLabel } from '../../lib/robot'

const TICK_MINUTES = 2
const clock = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' })

function stepKind(step: TimelineStep): 'ok' | 'retry' | 'error' | 'skipped' | 'relogin' {
  if (step.step === 'relogin') return 'relogin'
  if (step.step === 'retry') return 'retry'
  return step.outcome
}

interface Hover {
  step: TimelineStep
  left: number
  lane: number
}

/**
 * Worker-by-time lanes for the last few minutes. Each block is one robot step, placed from its
 * start to its end and colored by outcome, so retries, re-logins and slow saves are visible at a glance.
 */
export function Swimlanes({
  pool,
  focusJob,
  onFocusJob,
}: {
  pool: RobotPool
  focusJob: number | null
  onFocusJob: (job: number | null) => void
}) {
  const [hover, setHover] = useState<Hover | null>(null)
  const { timeline } = pool
  const lanes = [...new Set([...pool.workers.map((w) => w.name), ...timeline.steps.map((s) => s.worker)])]
  const live = pool.workers.some((worker) => worker.busy)
  const lastAt = timeline.end ? Date.parse(timeline.end) : null
  // While robots work, the window ends at the newest sign of life (a step, a frame or a heartbeat).
  const seen = pool.workers.flatMap((worker) => [worker.heartbeat_at, worker.frame_at]).filter((at) => at !== null)
  const end = Math.max(lastAt ?? 0, ...(live || lastAt === null ? seen.map((at) => Date.parse(at)) : []))
  const span = timeline.minutes * 60_000
  const start = end - span
  const position = (ms: number) => ((ms - start) / span) * 100

  const ticks: number[] = []
  const tickMs = TICK_MINUTES * 60_000
  if (end > 0) for (let t = Math.ceil(start / tickMs) * tickMs; t <= end; t += tickMs) ticks.push(t)

  // The first block of each job in a lane carries its reference, if there is room for it.
  const firstOfJob = new Map<string, number>()
  const jobWidth = new Map<string, number>()
  for (const step of timeline.steps) {
    const key = `${step.worker}|${step.job_id}`
    const from = Date.parse(step.at) - step.duration_ms
    if (!firstOfJob.has(key) || from < (firstOfJob.get(key) ?? Infinity)) firstOfJob.set(key, from)
    jobWidth.set(key, Math.max(jobWidth.get(key) ?? 0, Date.parse(step.at)))
  }

  const hovered = hover ? timeline.jobs[String(hover.step.job_id)] : undefined

  return (
    <section className="card lanes-card" aria-labelledby="lanes-title">
      <header className="card-header">
        <h2 id="lanes-title" className="card-title">
          <Icon name="activity" />
          Run timeline
        </h2>
        <span className="card-meta">
          {live ? (
            <span className="lanes-live">
              <span className="dot is-live" aria-hidden="true" />
              Live, last {timeline.minutes} minutes
            </span>
          ) : lastAt ? (
            <>
              {timeline.minutes} minutes up to the last step, <RelativeTime iso={timeline.end} />
            </>
          ) : (
            'No robot activity yet'
          )}
        </span>
      </header>
      <div className="lanes" onMouseLeave={() => setHover(null)}>
        <div className="lanes-axis" aria-hidden="true">
          {ticks.map((tick) => (
            <span key={tick} className="lanes-tick" style={{ left: `${position(tick)}%` }}>
              {clock.format(tick)}
            </span>
          ))}
        </div>
        {lanes.map((lane, laneIndex) => (
          <div key={lane} className="lane">
            <span className="lane-name mono">{lane}</span>
            <div className="lane-track" role="list" aria-label={`${lane} steps`}>
              {ticks.map((tick) => (
                <span key={tick} className="lane-grid" style={{ left: `${position(tick)}%` }} aria-hidden="true" />
              ))}
              {timeline.steps
                .filter((step) => step.worker === lane)
                .map((step) => {
                  const finished = Date.parse(step.at)
                  const from = finished - step.duration_ms
                  const left = Math.max(0, position(from))
                  const kind = stepKind(step)
                  const marker = step.duration_ms === 0
                  const width = marker ? 0 : Math.max(0.3, position(finished) - left)
                  const key = `${step.worker}|${step.job_id}`
                  const labelled = firstOfJob.get(key) === from && position(jobWidth.get(key) ?? 0) - left > 7
                  const job = timeline.jobs[String(step.job_id)]
                  const dim = focusJob !== null && focusJob !== step.job_id
                  return (
                    <button
                      key={step.id}
                      type="button"
                      role="listitem"
                      className={`lane-step is-${kind}${marker ? ' is-marker' : ''}${dim ? ' is-dim' : ''}${focusJob === step.job_id ? ' is-focus' : ''}`}
                      style={{ left: `${left}%`, width: marker ? undefined : `${width}%` }}
                      onMouseEnter={() => setHover({ step, left, lane: laneIndex })}
                      onFocus={() => setHover({ step, left, lane: laneIndex })}
                      onBlur={() => setHover(null)}
                      onClick={() => onFocusJob(focusJob === step.job_id ? null : step.job_id)}
                      aria-label={`${job?.reference ?? `job ${step.job_id}`}: ${stepLabel(step.step)}, ${step.outcome}, ${formatDuration(step.duration_ms)}`}
                    >
                      {labelled && <span className="lane-ref mono">{job?.reference}</span>}
                    </button>
                  )
                })}
            </div>
          </div>
        ))}
        {hover && (
          <div
            className="lanes-tip"
            style={{ left: `calc(var(--lane-label) + (100% - var(--lane-label)) * ${Math.min(hover.left, 88) / 100})`, top: `calc(30px + ${hover.lane} * 40px)` }}
            role="status"
          >
            <strong>{stepLabel(hover.step.step)}</strong>
            <span className="mono">{hovered?.reference ?? `job ${hover.step.job_id}`}</span>
            <span className="muted">
              {hovered ? (JOB_KIND_LABEL[hovered.kind] ?? hovered.kind) : ''}
              {hover.step.attempt > 1 && `, attempt ${hover.step.attempt}`}
            </span>
            <span>
              {hover.step.duration_ms > 0 ? formatDuration(hover.step.duration_ms) : 'instant'}, {hover.step.outcome}
            </span>
          </div>
        )}
      </div>
      <footer className="lanes-foot">
        <Legend
          items={[
            { label: 'Step done', color: 'var(--brand-fill)' },
            { label: 'Retried', color: 'var(--warn-fill)' },
            { label: 'Failed', color: 'var(--fail-fill)' },
            { label: 'Resumed', color: 'var(--subtle)' },
            { label: 'Re-login', color: 'var(--info-fill)' },
          ]}
        />
        <span className="muted">Click a block to follow its job.</span>
      </footer>
    </section>
  )
}
