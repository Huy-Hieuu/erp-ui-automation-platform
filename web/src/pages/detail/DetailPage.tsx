import { Link, useParams } from 'react-router'
import { api, type ApplicationDetail, type DecisionKind } from '../../api'
import { StatusChip } from '../../components/Chip'
import { Icon } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'
import { RuleResults } from '../../components/RuleResults'
import { EmptyState, ErrorBanner } from '../../components/States'
import { formatNumber } from '../../lib/format'
import { usePolling } from '../../lib/hooks'
import { ROBOT_ACTIVE_STATUSES } from '../../lib/meta'
import { AuditTrail } from './AuditTrail'
import { DecisionPanel } from './DecisionPanel'
import { DecisionSupportCard } from './DecisionSupportCard'
import { DetailSkeleton } from './DetailSkeleton'
import { Lifecycle } from './Lifecycle'
import { RobotTimeline } from './RobotTimeline'
import { Shareholders } from './ShareholderCard'
import './detail.css'

const ACTIVE_POLL_MS = 2000
const REVIEWER = 'registrar.demo'

export function DetailPage() {
  const { id = '' } = useParams()
  const { data, error, loading, reload } = usePolling(
    id,
    (signal) => api.getApplication(id, signal),
    (application: ApplicationDetail) => (ROBOT_ACTIVE_STATUSES[application.status] ? ACTIVE_POLL_MS : null),
  )

  const decide = async (decision: DecisionKind, reason: string) => {
    await api.decide(id, { decision, reason, reviewer: REVIEWER })
    reload()
  }

  return (
    <div className="page detail-page">
      <Link to="/queue" className="back-link">
        <Icon name="arrowLeft" size={14} />
        Review queue
      </Link>

      {data && error && <ErrorBanner error={error} onRetry={reload} />}
      {loading && <DetailSkeleton />}
      {!data && error && (
        <div className="card detail-missing">
          <EmptyState icon="alert" title="Application unavailable">
            <p>It may not exist, or the API is not reachable right now.</p>
            <p className="detail-missing-error">{error.message}</p>
            <button type="button" className="btn btn-sm" onClick={reload}>
              <Icon name="refresh" size={13} />
              Try again
            </button>
          </EmptyState>
        </div>
      )}
      {data && <DetailView application={data} onDecide={decide} />}
    </div>
  )
}

function DetailView({
  application,
  onDecide,
}: {
  application: ApplicationDetail
  onDecide: (decision: DecisionKind, reason: string) => Promise<void>
}) {
  const { company, erp } = application

  return (
    <>
      <header className="detail-header">
        <div className="detail-heading">
          <h1 className="page-title detail-title">{company.name_en}</h1>
          <p className="detail-name-ar arabic" dir="rtl" lang="ar">
            {company.name_ar}
          </p>
          <p className="detail-meta">
            <span className="mono detail-ref">{application.reference}</span>
            <span>
              Submitted <RelativeTime iso={application.created_at} />
            </span>
          </p>
        </div>
        <div className="detail-badges">
          <StatusChip status={application.status} />
          <span
            className={erp?.number ? 'erp-tag' : 'erp-tag is-empty'}
            title={erp?.number ? 'Registration number in the legacy ERP' : 'Not in the ERP yet'}
          >
            <Icon name="database" size={13} />
            {erp?.number ? <span className="mono">{erp.number}</span> : <span>No ERP number yet</span>}
            {erp?.verified && (
              <span className="erp-tag-verified" title="Read back from the ERP and matched">
                <Icon name="check" size={12} strokeWidth={3} />
                <span className="visually-hidden">verified</span>
              </span>
            )}
          </span>
        </div>
      </header>

      <Lifecycle application={application} />

      <div className="detail-grid">
        <div className="detail-main">
          <section className="card" aria-labelledby="company-title">
            <header className="card-header">
              <h2 id="company-title" className="card-title">
                <Icon name="building" />
                Company
              </h2>
            </header>
            <dl className="card-body facts">
              <div>
                <dt>Legal form</dt>
                <dd>{company.legal_form}</dd>
              </div>
              <div>
                <dt>Share capital</dt>
                <dd className="facts-number">{formatNumber(company.capital)}</dd>
              </div>
              <div>
                <dt>Contact</dt>
                <dd className="truncate">
                  <a href={`mailto:${application.contact_email}`} title={application.contact_email}>
                    {application.contact_email}
                  </a>
                </dd>
              </div>
              <div className="facts-wide">
                <dt>Activities</dt>
                <dd>
                  <ul className="activity-list">
                    {company.activities.map((activity) => (
                      <li key={activity.code} className="activity">
                        <span className="activity-code mono">{activity.code}</span>
                        <span>{activity.name}</span>
                      </li>
                    ))}
                  </ul>
                </dd>
              </div>
            </dl>
          </section>

          <section className="card" aria-labelledby="rules-title">
            <header className="card-header">
              <h2 id="rules-title" className="card-title">
                <Icon name="shield" />
                Rule checks
              </h2>
              <span className="card-meta">Registry rules, same result every time</span>
            </header>
            <div className="card-body">
              <RuleResults results={application.rule_results} />
            </div>
          </section>

          <Shareholders shareholders={application.shareholders} />
          <DecisionSupportCard support={application.decision_support} />
          <RobotTimeline jobs={application.jobs} />
          <AuditTrail entries={application.audit} />
        </div>

        <aside className="detail-aside">
          <div className="detail-sticky">
            <DecisionPanel application={application} onDecide={onDecide} />
            <dl className="record">
              <div>
                <dt>Reference</dt>
                <dd className="mono">{application.reference}</dd>
              </div>
              <div>
                <dt>ERP number</dt>
                <dd className={erp?.number ? 'mono' : 'subtle'}>{erp?.number ?? 'None yet'}</dd>
              </div>
              <div>
                <dt>Last update</dt>
                <dd>
                  <RelativeTime iso={application.updated_at} />
                </dd>
              </div>
            </dl>
          </div>
        </aside>
      </div>
    </>
  )
}
