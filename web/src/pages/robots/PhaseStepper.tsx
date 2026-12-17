import type { PhaseProgress, PhaseState } from '../../lib/robot'

const STATE_TEXT: Record<PhaseState, string> = {
  done: 'done',
  active: 'in progress',
  retrying: 'retrying',
  failed: 'failed',
  pending: 'not started',
}

/** Search, Create, Read back... as connected nodes; the active one pulses. */
export function PhaseStepper({ phases }: { phases: PhaseProgress[] }) {
  return (
    <ol className="phases" aria-label="Progress">
      {phases.map((phase) => (
        <li key={phase.key} className={`phase is-${phase.state}`} aria-label={`${phase.label}: ${STATE_TEXT[phase.state]}`}>
          <span className="phase-node" aria-hidden="true">
            {phase.state === 'done' && (
              <svg viewBox="0 0 24 24" width="10" height="10" fill="none" stroke="currentColor" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round">
                <path d="M20 6 9 17l-5-5" />
              </svg>
            )}
            {phase.state === 'failed' && (
              <svg viewBox="0 0 24 24" width="10" height="10" fill="none" stroke="currentColor" strokeWidth="3.4" strokeLinecap="round">
                <path d="M18 6 6 18M6 6l12 12" />
              </svg>
            )}
          </span>
          <span className="phase-label">{phase.label}</span>
        </li>
      ))}
    </ol>
  )
}
