import type { Job, JobStep } from '../../api'
import { JobStatusChip } from '../../components/Chip'
import { Icon, type IconName } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'
import { formatDuration } from '../../lib/format'
import { JOB_KIND_LABEL } from '../../lib/meta'
import { isRecovery, phaseProgress, stepLabel } from '../../lib/robot'

type StepTone = 'ok' | 'warn' | 'fail' | 'info'

interface StepView {
  tone: StepTone
  icon: IconName | null
  /** Plain-language account of what happened, for anything other than a clean step. */
  note: string | null
  /** Raw detail from the robot, when it adds something to the note. */
  detail: string | null
  outcome: string | null
}

/** Turns "ErpBusy: System Error: ..." into what the robot ran into. */
function troubleNote(detail: string): string {
  const kind = detail.split(':')[0]?.trim() ?? ''
  if (kind === 'ErpBusy') return 'ERP showed its busy page, so the robot waited and tried again'
  if (kind === 'SessionExpired') return 'ERP session expired mid-step, so the robot tried again'
  if (/timeout|timed out/i.test(detail)) return 'ERP took too long to answer, so the robot tried again'
  return 'Something went wrong, so the robot tried again'
}

function viewOf(step: JobStep): StepView {
  const detail = step.detail || null
  if (step.step === 'relogin')
    return { tone: 'info', icon: 'login', note: 'Session expired, signed in again', detail: null, outcome: null }
  if (step.step === 'retry')
    return {
      tone: 'warn',
      icon: 'repeat',
      note: detail ? detail.charAt(0).toUpperCase() + detail.slice(1) : 'Attempt failed, starting over',
      detail: null,
      outcome: 'New attempt',
    }
  switch (step.outcome) {
    case 'retry':
      return { tone: 'warn', icon: 'refresh', note: troubleNote(step.detail), detail, outcome: 'Retried' }
    case 'skipped': {
      const checkpoint = /\(([^)]+)\)/.exec(step.detail)?.[1]
      const note = checkpoint ? `Resumed from checkpoint (${checkpoint})` : 'Resumed from checkpoint'
      return { tone: 'info', icon: 'repeat', note, detail: null, outcome: 'Skipped' }
    }
    case 'error':
      return { tone: 'fail', icon: 'x', note: null, detail, outcome: 'Failed' }
    default:
      return { tone: 'ok', icon: null, note: null, detail, outcome: null }
  }
}

export function RobotTimeline({ jobs }: { jobs: Job[] }) {
  return (
    <section className="card detail-history" aria-labelledby="robot-title">
      <header className="card-header">
        <h2 id="robot-title" className="card-title">
          <Icon name="bot" />
          Robot runs
        </h2>
        <span className="card-meta">
          {jobs.length} {jobs.length === 1 ? 'run' : 'runs'}
        </span>
      </header>
      {jobs.length === 0 ? (
        <div className="card-body">
          <p className="muted">No robot runs yet.</p>
        </div>
      ) : (
        <div className="runs">
          {jobs.map((job) => (
            <RunBlock key={job.id} job={job} />
          ))}
        </div>
      )}
    </section>
  )
}

function RunBlock({ job }: { job: Job }) {
  const totalMs = job.steps.reduce((sum, step) => sum + step.duration_ms, 0)
  const workers = [...new Set(job.steps.map((step) => step.worker))]
  const phases = phaseProgress(job.kind, job.steps, job.status)
  const showError = job.last_error && !job.steps.some((step) => step.outcome === 'error')

  return (
    <article className="run" aria-label={`${JOB_KIND_LABEL[job.kind] ?? job.kind} run ${job.id}`}>
      <header className="run-head">
        <div className="run-title">
          <h3 className="run-kind">{JOB_KIND_LABEL[job.kind] ?? job.kind}</h3>
          <span className="run-id mono">#{job.id}</span>
          <JobStatusChip status={job.status} />
        </div>
        <dl className="run-stats">
          <div>
            <dt>Attempts</dt>
            <dd>{job.attempts}</dd>
          </div>
          <div>
            <dt>Time</dt>
            <dd>{totalMs > 0 ? formatDuration(totalMs) : '-'}</dd>
          </div>
          <div>
            <dt>Robot</dt>
            <dd>{workers.length > 0 ? workers.join(', ') : '-'}</dd>
          </div>
          <div>
            <dt>Started</dt>
            <dd>
              <RelativeTime iso={job.created_at} />
            </dd>
          </div>
        </dl>
      </header>

      {phases.length > 0 && (
        <ol className="phases" aria-label="Progress">
          {phases.map((phase) => (
            <li key={phase.key} className="phase" data-state={phase.state}>
              <span className="phase-bar" aria-hidden="true" />
              <span className="phase-label">
                {phase.label}
                {phase.state !== 'done' && phase.state !== 'pending' && (
                  <span className="visually-hidden">, {phase.state}</span>
                )}
              </span>
            </li>
          ))}
        </ol>
      )}

      {showError && (
        <p className="run-error">
          <Icon name="alert" size={14} />
          <span>{job.last_error}</span>
        </p>
      )}

      {job.steps.length > 0 ? (
        <ol className="steps">
          {job.steps.map((step, index) => {
            const view = viewOf(step)
            const recovery = view.tone !== 'ok' || isRecovery(step.step)
            return (
              <li
                key={`${step.at}-${index}`}
                className={recovery ? 'step is-recovery' : 'step'}
                data-tone={view.tone}
              >
                <span className="step-node" aria-hidden="true">
                  {view.icon && <Icon name={view.icon} size={11} strokeWidth={2.6} />}
                </span>
                <div className="step-main">
                  <div className="step-line">
                    <span className="step-name">{stepLabel(step.step)}</span>
                    {view.outcome && <span className="step-outcome">{view.outcome}</span>}
                    <span className="step-worker">{step.worker}</span>
                    <span className="step-duration">{step.duration_ms > 0 ? formatDuration(step.duration_ms) : '-'}</span>
                  </div>
                  {(view.note || view.detail) && (
                    <p className="step-note">
                      {view.note && <span className="step-why">{view.note}</span>}
                      {view.detail && <span className="step-detail">{view.detail}</span>}
                    </p>
                  )}
                </div>
              </li>
            )
          })}
        </ol>
      ) : (
        <p className="run-empty">
          {job.status === 'queued' ? 'Waiting for a free robot.' : 'No steps recorded for this run.'}
        </p>
      )}
    </article>
  )
}
