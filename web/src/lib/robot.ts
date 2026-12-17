import type { JobKind, JobStatus, StepOutcome } from '../api'

/** The phases a robot job moves through, in order, as shown in progress steppers. */
export type Phase = 'search' | 'create' | 'read_back' | 'shareholders' | 'status' | 'verify'

export const PHASES: Record<JobKind, { key: Phase; label: string }[]> = {
  'erp.register_application': [
    { key: 'search', label: 'Search' },
    { key: 'create', label: 'Create' },
    { key: 'read_back', label: 'Read back' },
    { key: 'shareholders', label: 'Shareholders' },
    { key: 'verify', label: 'Verify' },
  ],
  'erp.record_decision': [
    { key: 'search', label: 'Search' },
    { key: 'status', label: 'Set status' },
    { key: 'verify', label: 'Verify' },
  ],
}

/** Steps that recover from trouble rather than move the job forward. */
export function isRecovery(step: string): boolean {
  return step === 'relogin' || step === 'retry'
}

/** Which phase a recorded step belongs to; recovery markers belong to none. */
export function stepPhase(step: string): Phase | null {
  const base = step.split(':')[0] ?? step
  if (base === 'find_existing') return 'search'
  if (base === 'create') return 'create'
  if (base === 'read_back' || base === 'correct') return 'read_back'
  if (base.startsWith('shareholder_')) return 'shareholders'
  if (base === 'set_status') return 'status'
  if (base === 'verify') return 'verify'
  return null
}

/** "shareholder_2:check" -> "Check shareholder 2", "find_existing" -> "Search ERP". */
export function stepLabel(step: string): string {
  const [base = step, suffix] = step.split(':')
  const shareholder = /^shareholder_(\d+)$/.exec(base)
  const name = shareholder
    ? `shareholder ${shareholder[1]}`
    : ({
        find_existing: 'search ERP',
        create: 'create record',
        read_back: 'read back',
        correct: 'correct field',
        set_status: 'set status',
        verify: 'verify',
        relogin: 're-login',
        retry: 'retry job',
      }[base] ?? base.replace(/_/g, ' '))
  const text = suffix === 'check' ? `check ${name} saved` : name
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export type PhaseState = 'done' | 'active' | 'retrying' | 'failed' | 'pending'

export interface PhaseProgress {
  key: Phase
  label: string
  state: PhaseState
}

interface StepLike {
  step: string
  outcome: StepOutcome
}

/**
 * Progress of one attempt through its phases. Steps are recorded when they finish, so while a
 * job runs the phase after the last finished step is the one in progress (a shareholder step
 * keeps the shareholders phase open, since more shareholders may follow).
 */
export function phaseProgress(kind: JobKind, steps: StepLike[], status: JobStatus): PhaseProgress[] {
  const phases = PHASES[kind] ?? []
  if (status === 'succeeded') return phases.map((phase) => ({ ...phase, state: 'done' }))

  const last = steps.filter((s) => stepPhase(s.step) !== null).at(-1)
  const lastIndex = last ? phases.findIndex((p) => p.key === stepPhase(last.step)) : -1
  const troubled = last?.outcome === 'retry' || steps.at(-1)?.step === 'retry'
  const failing = status === 'failed' || status === 'dead'

  // `cursor` is the phase being worked on (or that broke); everything before it is done.
  let cursor = lastIndex + 1
  let state: PhaseState = status === 'running' ? 'active' : failing ? 'failed' : 'pending'
  if (last?.outcome === 'error' || (troubled && failing)) {
    cursor = lastIndex
    state = 'failed'
  } else if (troubled) {
    cursor = lastIndex
    state = 'retrying'
  } else if (status === 'running' && phases[lastIndex]?.key === 'shareholders') {
    cursor = lastIndex
  }
  cursor = Math.min(Math.max(cursor, 0), phases.length - 1)

  return phases.map((phase, i) => ({
    ...phase,
    state: i < cursor ? 'done' : i === cursor ? state : 'pending',
  }))
}
