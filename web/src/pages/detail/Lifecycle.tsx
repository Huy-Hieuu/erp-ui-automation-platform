import type { ReactNode } from 'react'
import type { ApplicationDetail, Job } from '../../api'
import { Icon } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'
import { ROBOT_ACTIVE_STATUSES } from '../../lib/meta'

export type StageState = 'done' | 'current' | 'pending' | 'failed'
type StageKey = 'submitted' | 'entered' | 'verified' | 'decision' | 'written'

export interface Stage {
  key: StageKey
  label: string
  state: StageState
  /** A robot is working on this stage right now. */
  live: boolean
  /** Colors a finished decision stage by its outcome. */
  tone?: 'ok' | 'fail'
}

const STAGE_LABEL: Record<StageKey, string> = {
  submitted: 'Submitted',
  entered: 'Entered in ERP',
  verified: 'Read-back verified',
  decision: 'Registrar decision',
  written: 'Written back to ERP',
}

const STAGE_ORDER: StageKey[] = ['submitted', 'entered', 'verified', 'decision', 'written']

function lastJob(jobs: Job[], kind: Job['kind']): Job | undefined {
  return jobs.filter((job) => job.kind === kind).at(-1)
}

/** Which stage broke when the robot gave up: decision write-back, read-back, or entry itself. */
function failedStage(application: ApplicationDetail): StageKey {
  const failing = application.jobs.filter((job) => job.status === 'failed' || job.status === 'dead').at(-1)
  if (failing?.kind === 'erp.record_decision') return 'written'
  return application.erp?.entered_at ? 'verified' : 'entered'
}

/** Derives the five lifecycle stages from what the API knows about the application. */
export function lifecycleStages(application: ApplicationDetail): Stage[] {
  const { status, erp, decision, jobs } = application
  const final = status === 'approved' || status === 'rejected'
  const written = final || lastJob(jobs, 'erp.record_decision')?.status === 'succeeded'
  const done: Record<StageKey, boolean> = {
    submitted: true,
    entered: Boolean(erp?.entered_at) || final,
    verified: Boolean(erp?.verified) || final,
    decision: decision !== null || final,
    written,
  }
  const failed = status === 'erp_failed' ? failedStage(application) : null
  const current = STAGE_ORDER.find((key) => !done[key])
  const robotActive = Boolean(ROBOT_ACTIVE_STATUSES[status])

  return STAGE_ORDER.map((key) => {
    const state: StageState =
      key === failed ? 'failed' : done[key] ? 'done' : key === current && failed === null ? 'current' : 'pending'
    const decided = key === 'decision' ? decision?.decision : undefined
    return {
      key,
      label: decided ? (decided === 'approve' ? 'Approved' : 'Rejected') : STAGE_LABEL[key],
      state,
      live: state === 'current' && robotActive,
      tone: decided ? (decided === 'approve' ? 'ok' : 'fail') : undefined,
    }
  })
}

function StageNote({ stage, application }: { stage: Stage; application: ApplicationDetail }) {
  const { erp, decision, jobs, status } = application
  const register = lastJob(jobs, 'erp.register_application')
  const record = lastJob(jobs, 'erp.record_decision')
  const by = (job: Job | undefined): ReactNode => {
    const worker = job?.steps.at(-1)?.worker
    return worker ? <span className="lifecycle-by">by {worker}</span> : null
  }

  if (stage.state === 'failed') return <span>The robot stopped here</span>

  switch (stage.key) {
    case 'submitted':
      return (
        <>
          <RelativeTime iso={application.created_at} />
          <span className="lifecycle-by">from the portal</span>
        </>
      )
    case 'entered':
      if (stage.state === 'done' && erp?.entered_at)
        return (
          <>
            <RelativeTime iso={erp.entered_at} />
            {by(register)}
          </>
        )
      if (stage.state === 'current') return <span>{status === 'erp_entering' ? 'Robot typing it in now' : 'Waiting for a free robot'}</span>
      return stage.state === 'done' ? <span>Done</span> : <span>Not yet</span>
    case 'verified':
      if (stage.state === 'done') return <span>{erp?.number ? 'ERP record matches the form' : 'Done'}</span>
      if (stage.state === 'current') return <span>Robot reading it back</span>
      return <span>Not yet</span>
    case 'decision':
      if (decision)
        return (
          <>
            <RelativeTime iso={decision.decided_at} />
            <span className="lifecycle-by">by {decision.decided_by}</span>
          </>
        )
      if (stage.state === 'current') return <span>Waiting for you</span>
      return <span>{stage.state === 'done' ? 'Done' : 'Opens after verification'}</span>
    case 'written':
      if (stage.state === 'done' && record?.finished_at)
        return (
          <>
            <RelativeTime iso={record.finished_at} />
            {by(record)}
          </>
        )
      if (stage.state === 'current') return <span>Robot writing it now</span>
      return <span>{stage.state === 'done' ? 'Done' : 'Not yet'}</span>
  }
}

function StageNode({ stage }: { stage: Stage }) {
  if (stage.live) return <span className="dot is-live" />
  if (stage.state === 'failed') return <Icon name="x" size={12} strokeWidth={3} />
  if (stage.state === 'done') return <Icon name={stage.tone === 'fail' ? 'x' : 'check'} size={12} strokeWidth={3} />
  return null
}

const STATE_TEXT: Record<StageState, string> = {
  done: 'done',
  current: 'in progress',
  pending: 'not started',
  failed: 'failed',
}

export function Lifecycle({ application }: { application: ApplicationDetail }) {
  const stages = lifecycleStages(application)
  const failed = stages.find((stage) => stage.state === 'failed')

  return (
    <section className="card lifecycle" aria-label="Application lifecycle">
      <ol className="lifecycle-steps">
        {stages.map((stage) => (
          <li
            key={stage.key}
            className="lifecycle-step"
            data-state={stage.state}
            data-tone={stage.tone}
            data-live={stage.live || undefined}
            aria-current={stage.state === 'current' ? 'step' : undefined}
          >
            <span className="lifecycle-node" aria-hidden="true">
              <StageNode stage={stage} />
            </span>
            <span className="lifecycle-text">
              <span className="lifecycle-label">
                {stage.label}
                <span className="visually-hidden">, {STATE_TEXT[stage.state]}</span>
              </span>
              <span className="lifecycle-note">
                <StageNote stage={stage} application={application} />
              </span>
            </span>
          </li>
        ))}
      </ol>
      {failed && (
        <div className="lifecycle-error" role="alert">
          <Icon name="alert" size={16} />
          <div>
            <p className="lifecycle-error-title">
              {failed.key === 'written' ? 'The robot could not write the decision into the ERP.' : 'The robot could not finish ERP entry.'}
            </p>
            {application.last_error && <p className="lifecycle-error-text">{application.last_error}</p>}
          </div>
        </div>
      )}
    </section>
  )
}
