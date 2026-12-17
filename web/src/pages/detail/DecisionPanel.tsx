import { useId, useRef, useState } from 'react'
import { Link } from 'react-router'
import type { ApplicationDetail, DecisionKind } from '../../api'
import { RecommendationChip } from '../../components/Chip'
import { Icon } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'
import { formatPercent } from '../../lib/format'

interface DecisionPanelProps {
  application: Pick<ApplicationDetail, 'status' | 'decision' | 'decision_support'>
  onDecide: (decision: DecisionKind, reason: string) => Promise<void>
}

const WAITING_COPY: Partial<Record<ApplicationDetail['status'], string>> = {
  submitted: 'Received. Waiting to be queued for ERP entry.',
  queued_for_erp: 'Waiting for a robot to enter it into the ERP.',
  erp_entering: 'A robot is entering it into the ERP right now.',
}

export function DecisionPanel({ application, onDecide }: DecisionPanelProps) {
  const reasonId = useId()
  const reasonRef = useRef<HTMLTextAreaElement>(null)
  const [reason, setReason] = useState('')
  const [pending, setPending] = useState<DecisionKind | null>(null)
  const [queued, setQueued] = useState<DecisionKind | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [reasonMissing, setReasonMissing] = useState(false)

  const { status, decision, decision_support: support } = application
  const isFinal = status === 'approved' || status === 'rejected'
  const isQueued = status === 'decision_queued' || (queued !== null && status === 'in_review')
  const canDecide = status === 'in_review' && pending === null && !isQueued

  const submit = async (kind: DecisionKind) => {
    const trimmed = reason.trim()
    if (kind === 'reject' && !trimmed) {
      setReasonMissing(true)
      reasonRef.current?.focus()
      return
    }
    setReasonMissing(false)
    setError(null)
    setPending(kind)
    try {
      await onDecide(kind, trimmed)
      setQueued(kind)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setPending(null)
    }
  }

  const queuedKind = decision?.decision ?? queued

  return (
    <section className="card decision-panel" data-open={canDecide || undefined} aria-labelledby="decision-title">
      <header className="decision-head">
        <h2 id="decision-title" className="decision-title">
          <Icon name="gavel" />
          Registrar decision
        </h2>
        {support && !isFinal && (
          <p className="decision-hint">
            <span>AI suggests</span>
            <RecommendationChip recommendation={support.recommendation} />
            <span className="decision-hint-confidence">{formatPercent(support.confidence)} sure</span>
          </p>
        )}
      </header>

      <div className="decision-body">
        {isFinal && decision && (
          <div className={`decision-outcome is-${decision.decision}`}>
            <Icon name={decision.decision === 'approve' ? 'checkCircle' : 'xCircle'} size={20} />
            <div className="decision-outcome-text">
              <p className="decision-outcome-title">{decision.decision === 'approve' ? 'Approved' : 'Rejected'}</p>
              <p className="decision-outcome-meta">
                <span>by {decision.decided_by}</span>
                <RelativeTime iso={decision.decided_at} />
              </p>
              {decision.reason && <blockquote className="decision-reason-quote">{decision.reason}</blockquote>}
            </div>
          </div>
        )}

        {isFinal && !decision && (
          <p className="decision-status">This application is {status}. The decision is recorded in the ERP.</p>
        )}

        {isQueued && (
          <div className="decision-queued" role="status">
            <span className="dot is-live" aria-hidden="true" />
            <div>
              <p className="decision-queued-title">Decision queued{queuedKind && `: ${queuedKind}`}</p>
              <p className="decision-queued-text">A robot is writing it into the ERP. This page updates on its own.</p>
            </div>
          </div>
        )}

        {WAITING_COPY[status] && (
          <div className="decision-status">
            <Icon name="clock" size={15} />
            <span>{WAITING_COPY[status]} You can decide once the ERP record is verified.</span>
          </div>
        )}

        {status === 'erp_failed' && (
          <div className="decision-status is-error">
            <Icon name="alert" size={15} />
            <span>
              ERP entry failed, so there is nothing to decide yet. Retry the job from <Link to="/robots">Robots</Link>.
            </span>
          </div>
        )}

        {!isFinal && (
          <>
            <div className="field">
              <label className="field-label" htmlFor={reasonId}>
                Reason
              </label>
              <textarea
                id={reasonId}
                ref={reasonRef}
                className="textarea"
                data-testid="decision-reason"
                placeholder="Shared with the applicant. Required to reject."
                value={reason}
                disabled={!canDecide}
                aria-invalid={reasonMissing}
                onChange={(event) => {
                  setReason(event.target.value)
                  if (event.target.value.trim()) setReasonMissing(false)
                }}
              />
              {reasonMissing && <span className="field-error">A reason is required to reject.</span>}
            </div>
            <div className="decision-actions">
              <button
                type="button"
                className="btn btn-lg btn-danger"
                data-testid="reject-button"
                disabled={!canDecide}
                onClick={() => void submit('reject')}
              >
                {pending === 'reject' ? <span className="spinner" /> : <Icon name="x" />}
                Reject
              </button>
              <button
                type="button"
                className="btn btn-lg btn-success"
                data-testid="approve-button"
                disabled={!canDecide}
                onClick={() => void submit('approve')}
              >
                {pending === 'approve' ? <span className="spinner" /> : <Icon name="check" />}
                Approve
              </button>
            </div>
            {error && (
              <p className="field-error" role="alert">
                {error}
              </p>
            )}
            <p className="decision-note">Signed as registrar.demo. A robot writes your decision into the ERP.</p>
          </>
        )}
      </div>
    </section>
  )
}
