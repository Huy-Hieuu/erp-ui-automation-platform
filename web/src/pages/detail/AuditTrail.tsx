import type { AuditEntry } from '../../api'
import { Icon } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'

function actorKind(actor: string): string {
  if (actor.startsWith('robot')) return 'robot'
  if (actor === 'portal' || actor === 'system') return actor
  return 'person'
}

function formatDetail(value: unknown): string {
  if (value === null || value === undefined) return '-'
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}

export function AuditTrail({ entries }: { entries: AuditEntry[] }) {
  return (
    <section className="card" aria-labelledby="audit-title">
      <header className="card-header">
        <h2 id="audit-title" className="card-title">
          <Icon name="list" />
          Audit trail
        </h2>
        <span className="card-meta">
          {entries.length} {entries.length === 1 ? 'event' : 'events'}
        </span>
      </header>
      {entries.length === 0 ? (
        <div className="card-body">
          <p className="muted">No audit events recorded.</p>
        </div>
      ) : (
        <ol className="audit">
          {entries.map((entry) => {
            const details = Object.entries(entry.details ?? {})
            return (
              <li key={entry.id} className="audit-row">
                <RelativeTime iso={entry.at} className="audit-time" />
                <span className="audit-actor" data-kind={actorKind(entry.actor)}>
                  {entry.actor}
                </span>
                <div className="audit-main">
                  <span className="audit-action mono">{entry.action}</span>
                  {details.length > 0 && (
                    <span className="audit-details">
                      {details.map(([key, value]) => (
                        <span key={key} className="audit-kv">
                          <span className="audit-k">{key}</span>
                          <span className="audit-v">{formatDetail(value)}</span>
                        </span>
                      ))}
                    </span>
                  )}
                </div>
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
