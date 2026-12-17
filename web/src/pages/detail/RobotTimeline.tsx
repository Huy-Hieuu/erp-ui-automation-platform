import type { Job, JobStep, StepOutcome } from '../../api'
import { Chip, JobStatusChip } from '../../components/Chip'
import { Icon, type IconName } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'
import { formatDuration, humanize } from '../../lib/format'
import { JOB_KIND_LABEL, type Tone } from '../../lib/meta'

const OUTCOME_ICON: Record<StepOutcome, IconName> = { ok: 'check', retry: 'refresh', error: 'x', skipped: 'minusCircle' }
const OUTCOME_TONE: Record<StepOutcome, Tone> = { ok: 'green', retry: 'amber', error: 'red', skipped: 'neutral' }

/** Recovery steps: the robot hit a problem and worked around it. */
function isRecovery(step: JobStep): boolean {
  return step.step === 'retry' || step.step === 'relogin' || step.outcome === 'retry'
}

export function RobotTimeline({ jobs }: { jobs: Job[] }) {
  return (
    <section className="card" aria-labelledby="robot-title">
      <header className="card-header">
        <h2 id="robot-title" className="card-title">
          <Icon name="bot" />
          Robot activity
        </h2>
        <span className="card-meta">
          {jobs.length} {jobs.length === 1 ? 'job' : 'jobs'}
        </span>
      </header>
      <div className="card-body">
        {jobs.length === 0 ? (
          <p className="muted">No robot jobs yet.</p>
        ) : (
          <div className="jobs">
            {jobs.map((job) => (
              <JobBlock key={job.id} job={job} />
            ))}
          </div>
        )}
      </div>
    </section>
  )
}

function JobBlock({ job }: { job: Job }) {
  const totalMs = job.steps.reduce((sum, step) => sum + step.duration_ms, 0)
  const recoveries = job.steps.filter(isRecovery).length

  return (
    <div className="job">
      <div className="job-head">
        <span className="job-kind">{JOB_KIND_LABEL[job.kind] ?? job.kind}</span>
        <span className="job-id mono">#{job.id}</span>
        <JobStatusChip status={job.status} />
        <span className="job-meta">
          {job.attempts} {job.attempts === 1 ? 'attempt' : 'attempts'}
          {totalMs > 0 && <> · {formatDuration(totalMs)}</>}
          {recoveries > 0 && (
            <>
              {' '}
              · {recoveries} {recoveries === 1 ? 'recovery' : 'recoveries'}
            </>
          )}
        </span>
        <RelativeTime iso={job.created_at} className="job-time" />
      </div>
      {job.last_error && (
        <p className="job-error">
          <Icon name="alert" size={14} />
          <span className="mono">{job.last_error}</span>
        </p>
      )}
      {job.steps.length > 0 && (
        <ol className="timeline">
          {job.steps.map((step, index) => (
            <li
              key={`${step.at}-${index}`}
              className={isRecovery(step) ? 'step is-recovery' : 'step'}
              data-outcome={step.outcome}
            >
              <span className="step-marker" aria-hidden="true">
                <Icon
                  name={step.step === 'relogin' ? 'login' : OUTCOME_ICON[step.outcome]}
                  size={11}
                  strokeWidth={2.6}
                />
              </span>
              <div className="step-body">
                <div className="step-line">
                  <span className="step-name">{humanize(step.step)}</span>
                  {step.outcome !== 'ok' && (
                    <Chip tone={OUTCOME_TONE[step.outcome]} size="sm">
                      {step.outcome}
                    </Chip>
                  )}
                  <span className="step-worker mono">{step.worker}</span>
                  <span className="step-duration">{formatDuration(step.duration_ms)}</span>
                  <RelativeTime iso={step.at} className="step-time" />
                </div>
                {step.detail && <p className="step-detail">{step.detail}</p>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
