import { useRef } from 'react'
import { Link } from 'react-router'
import { api, type RobotStep, type RobotWorker } from '../../api'
import { Icon, type IconName } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'
import { formatDuration, formatNumber } from '../../lib/format'
import { JOB_KIND_LABEL } from '../../lib/meta'
import { isRecovery, phaseProgress, stepLabel } from '../../lib/robot'
import { PhaseStepper } from './PhaseStepper'

type WorkerState = 'working' | 'idle' | 'offline'

const STATE_LABEL: Record<WorkerState, string> = { working: 'Working', idle: 'Idle', offline: 'Offline' }
const RECENT_STEPS = 5

function plural(count: number, one: string, many = `${one}s`): string {
  return `${formatNumber(count)} ${count === 1 ? one : many}`
}

/** What a recovery or unusual step means, in plain words. */
function stepNote(step: RobotStep): { icon: IconName; text: string; tone: 'warn' | 'fail' | 'brand' } | null {
  if (step.step === 'relogin') return { icon: 'key', text: 'Session expired, signed in again', tone: 'warn' }
  if (step.step === 'retry') return { icon: 'repeat', text: step.detail || 'Attempt failed, retrying', tone: 'warn' }
  if (step.outcome === 'retry') return { icon: 'refresh', text: step.detail || 'Retrying', tone: 'warn' }
  if (step.outcome === 'skipped') return { icon: 'database', text: step.detail || 'Already done, resumed', tone: 'brand' }
  if (step.outcome === 'error') return { icon: 'alert', text: step.detail || 'Failed', tone: 'fail' }
  return null
}

export function WorkerCard({ worker }: { worker: RobotWorker }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const state: WorkerState = !worker.online ? 'offline' : worker.busy ? 'working' : 'idle'
  const job = worker.job
  const attempt = Math.max(0, ...worker.steps.map((step) => step.attempt))
  const steps = worker.steps.filter((step) => step.attempt === attempt)
  const recent = steps.slice(-RECENT_STEPS).reverse()
  const recoveries = steps.filter((step) => isRecovery(step.step) || step.outcome === 'retry').length
  const phases = job ? phaseProgress(job.kind, steps, worker.busy ? 'running' : job.status) : []
  const frame = worker.frame_at ? api.robotFrameUrl(worker.name, worker.frame_at) : null

  return (
    <article className={`worker card is-${state}`} aria-labelledby={`worker-${worker.name}`}>
      <header className="worker-head">
        <h3 id={`worker-${worker.name}`} className="worker-name mono">
          {worker.name}
        </h3>
        <span className={`worker-state is-${state}`}>
          <span className={state === 'working' ? 'dot is-live' : 'dot'} aria-hidden="true" />
          {STATE_LABEL[state]}
        </span>
        <span className="worker-seen">
          {state === 'offline' ? (
            <>
              Last seen <RelativeTime iso={worker.heartbeat_at ?? worker.stats.last_step_at} />
            </>
          ) : (
            <>
              {plural(worker.stats.jobs, 'job')} in 24h
              {worker.stats.recoveries > 0 && <>, {plural(worker.stats.recoveries, 'recovery', 'recoveries')}</>}
            </>
          )}
        </span>
      </header>

      <div className="worker-body">
        <button
          type="button"
          className="worker-frame"
          onClick={() => dialog.current?.showModal()}
          disabled={!frame}
          aria-label={frame ? `Open the latest screen captured by ${worker.name}` : 'No screen captured yet'}
        >
          {frame ? (
            <img src={frame} alt="" width={1280} height={900} loading="lazy" decoding="async" />
          ) : (
            <span className="worker-frame-empty">
              <Icon name="monitor" size={20} />
              No screen yet
            </span>
          )}
          {frame && worker.frame_step && (
            <span className="worker-frame-caption">
              <Icon name="camera" size={12} />
              {stepLabel(worker.frame_step)}
              <RelativeTime iso={worker.frame_at} className="worker-frame-time" />
            </span>
          )}
          {state === 'working' && <span className="worker-frame-live">Live</span>}
        </button>

        <div className="worker-job">
          {job ? (
            <>
              <div className="worker-job-head">
                <span className="worker-job-kind">
                  {worker.busy ? 'Now' : 'Last job'}: {JOB_KIND_LABEL[job.kind] ?? job.kind}
                  {attempt > 1 && <span className="worker-attempt">attempt {attempt}</span>}
                </span>
                <Link to={`/applications/${job.application_id}`} className="worker-job-company truncate" title={job.company_name_en}>
                  {job.company_name_en}
                </Link>
                <span className="worker-job-ref mono">{job.reference}</span>
              </div>
              <ol className="worker-steps" aria-label="Latest steps, newest first">
                {recent.map((step, index) => {
                  const note = stepNote(step)
                  return (
                    <li key={`${step.at}-${step.step}-${index}`} className={note ? `worker-step has-note is-${note.tone}` : 'worker-step'}>
                      <span className="worker-step-icon" aria-hidden="true">
                        <Icon name={note?.icon ?? 'check'} size={12} strokeWidth={2.2} />
                      </span>
                      <span className="worker-step-text">
                        <span className="worker-step-name">{stepLabel(step.step)}</span>
                        {note && <span className="worker-step-note truncate" title={note.text}>{note.text}</span>}
                      </span>
                      <span className="worker-step-time num">{step.duration_ms > 0 ? formatDuration(step.duration_ms) : ''}</span>
                    </li>
                  )
                })}
              </ol>
              {recoveries > 0 && (
                <p className="worker-recovered">
                  <Icon name="shield" size={13} />
                  Recovered {recoveries} {recoveries === 1 ? 'time' : 'times'} in this run
                </p>
              )}
            </>
          ) : (
            <p className="worker-job-empty">Waiting for the first job.</p>
          )}
        </div>
      </div>

      {job && (
        <footer className="worker-foot">
          <PhaseStepper phases={phases} />
        </footer>
      )}

      {frame && (
        <dialog
          ref={dialog}
          className="frame-dialog"
          aria-label={`Latest screen from ${worker.name}`}
          onClick={(event) => {
            if (event.target === event.currentTarget) event.currentTarget.close()
          }}
        >
          <div className="frame-dialog-head">
            <span className="mono">{worker.name}</span>
            {worker.frame_step && <span>{stepLabel(worker.frame_step)}</span>}
            <span className="muted">Personal data is masked before the screen leaves the robot.</span>
            <button type="button" className="icon-btn" onClick={() => dialog.current?.close()} aria-label="Close">
              <Icon name="x" size={16} />
            </button>
          </div>
          <img src={frame} alt={`ERP screen at step ${worker.frame_step ?? ''}`} width={1280} height={900} />
        </dialog>
      )}
    </article>
  )
}

export function WorkerCardSkeleton() {
  return (
    <div className="worker card" aria-hidden="true">
      <div className="worker-head">
        <span className="skeleton" style={{ width: 70 }} />
        <span className="skeleton" style={{ width: 90 }} />
      </div>
      <div className="worker-body">
        <div className="worker-frame">
          <span className="skeleton worker-frame-skeleton" />
        </div>
        <div className="worker-job">
          <span className="skeleton" style={{ width: '60%' }} />
          <span className="skeleton" style={{ width: '80%', marginTop: 10 }} />
          <span className="skeleton" style={{ width: '70%', marginTop: 10 }} />
        </div>
      </div>
    </div>
  )
}
