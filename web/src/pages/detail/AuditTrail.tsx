import type { ReactNode } from 'react'
import type { AuditEntry } from '../../api'
import { Icon, type IconName } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'
import { formatPercent, humanize } from '../../lib/format'
import { JOB_KIND_LABEL } from '../../lib/meta'

const ACTION_LABEL: Record<string, string> = {
  'application.submitted': 'Application submitted',
  'document.read': 'Passport read',
  'rules.evaluated': 'Registry rules checked',
  'decision_support.generated': 'AI suggestion ready',
  'erp.job_enqueued': 'Robot run queued',
  'erp.record_entered': 'Entered in the ERP',
  'erp.record_verified': 'ERP record read back and verified',
  'registrar.decision': 'Registrar decided',
  'erp.decision_recorded': 'Decision written to the ERP',
  'erp.job_failed': 'Robot run failed',
}

function actorIcon(actor: string): IconName {
  if (actor.startsWith('robot')) return 'bot'
  if (actor === 'portal') return 'globe'
  if (actor === 'system') return 'zap'
  return 'gavel'
}

const num = (value: unknown) => (typeof value === 'number' ? value : null)
const text = (value: unknown) => (typeof value === 'string' || typeof value === 'number' ? String(value) : null)

/** The one or two details worth reading for each action; ids stay in mono. */
function summary(entry: AuditEntry): ReactNode {
  const d = entry.details ?? {}
  switch (entry.action) {
    case 'document.read': {
      const confidence = num(d.confidence)
      return confidence === null ? null : `${formatPercent(confidence)} confidence`
    }
    case 'rules.evaluated':
      return `${text(d.pass) ?? 0} passed, ${text(d.warn) ?? 0} warnings, ${text(d.fail) ?? 0} failed`
    case 'decision_support.generated': {
      const recommendation = text(d.recommendation)
      return recommendation ? `Suggests ${humanize(recommendation).toLowerCase()}` : null
    }
    case 'erp.job_enqueued':
      return (
        <>
          {JOB_KIND_LABEL[text(d.kind) ?? ''] ?? text(d.kind)} <span className="mono">#{text(d.job_id)}</span>
        </>
      )
    case 'erp.record_entered':
    case 'erp.decision_recorded':
      return d.erp_number ? <span className="mono">{text(d.erp_number)}</span> : null
    case 'erp.record_verified': {
      const relogins = num(d.relogins) ?? 0
      return `${text(d.fields_checked) ?? 'All'} fields checked${relogins > 0 ? `, ${relogins} re-login${relogins === 1 ? '' : 's'}` : ''}`
    }
    case 'registrar.decision':
      return text(d.decision) === 'approve' ? 'Approved' : text(d.decision) === 'reject' ? 'Rejected' : null
    case 'erp.job_failed':
      return text(d.error)
    case 'application.submitted': {
      const count = num(d.shareholders)
      return count === null ? null : `${count} shareholder${count === 1 ? '' : 's'}`
    }
    default:
      return null
  }
}

export function AuditTrail({ entries }: { entries: AuditEntry[] }) {
  const ordered = [...entries].sort((a, b) => a.at.localeCompare(b.at) || a.id - b.id)

  return (
    <section className="card detail-history" aria-labelledby="audit-title">
      <header className="card-header">
        <h2 id="audit-title" className="card-title">
          <Icon name="list" />
          Audit trail
        </h2>
        <span className="card-meta">
          {entries.length} {entries.length === 1 ? 'event' : 'events'}
        </span>
      </header>
      {ordered.length === 0 ? (
        <div className="card-body">
          <p className="muted">No audit events recorded.</p>
        </div>
      ) : (
        <ol className="audit">
          {ordered.map((entry) => {
            const detail = summary(entry)
            return (
              <li key={entry.id} className="audit-row" data-action={entry.action}>
                <span className="audit-icon" aria-hidden="true">
                  <Icon name={actorIcon(entry.actor)} size={14} />
                </span>
                <div className="audit-main">
                  <p className="audit-action">{ACTION_LABEL[entry.action] ?? humanize(entry.action)}</p>
                  <p className="audit-sub">
                    <span className="audit-actor">{entry.actor}</span>
                    {detail && <span className="audit-detail">{detail}</span>}
                  </p>
                </div>
                <RelativeTime iso={entry.at} className="audit-time" />
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
