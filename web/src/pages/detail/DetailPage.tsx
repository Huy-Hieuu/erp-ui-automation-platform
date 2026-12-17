import { Link, useParams } from 'react-router'
import { api, type ApplicationDetail, type DecisionKind } from '../../api'
import { StatusChip } from '../../components/Chip'
import { Icon } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'
import { RuleResults } from '../../components/RuleResults'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/States'
import { formatNumber } from '../../lib/format'
import { usePolling } from '../../lib/hooks'
import { ROBOT_ACTIVE_STATUSES } from '../../lib/meta'
import { AuditTrail } from './AuditTrail'
import { DecisionPanel } from './DecisionPanel'
import { DecisionSupportCard } from './DecisionSupportCard'
import { RobotTimeline } from './RobotTimeline'
import { ShareholderCard } from './ShareholderCard'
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
      <Link to="/" className="back-link">
        <Icon name="arrowLeft" size={14} />
        Review queue
      </Link>

      {error && <ErrorBanner error={error} onRetry={reload} />}
      {loading && <LoadingBlock label="Loading application" />}
      {!data && error && (
        <EmptyState icon="alert" title="Application unavailable">
          It may not exist, or the API is not reachable.
        </EmptyState>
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
          <p className="detail-eyebrow">
            <span className="mono">{application.reference}</span>
            <span aria-hidden="true">·</span>
            <span>
              Submitted <RelativeTime iso={application.created_at} />
            </span>
          </p>
          <h1 className="page-title">{company.name_en}</h1>
          <p className="detail-name-ar arabic" dir="rtl" lang="ar">
            {company.name_ar}
          </p>
        </div>
        <div className="detail-badges">
          <StatusChip status={application.status} />
          <span className={erp?.number ? 'erp-tag' : 'erp-tag is-empty'} title="Registration number in the legacy ERP">
            <span className="erp-tag-label">ERP</span>
            {erp?.number ? <span className="mono">{erp.number}</span> : <span>not entered</span>}
            {erp?.verified && (
              <>
                <Icon name="check" size={13} strokeWidth={2.5} />
                <span className="visually-hidden">verified</span>
              </>
            )}
          </span>
        </div>
      </header>

      {application.status === 'erp_failed' && application.last_error && (
        <div className="detail-alert" role="alert">
          <Icon name="alert" />
          <div>
            <strong>The robot could not complete ERP entry.</strong>
            <p className="mono">{application.last_error}</p>
          </div>
        </div>
      )}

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
                <dt>Name (English)</dt>
                <dd>{company.name_en}</dd>
              </div>
              <div>
                <dt>Name (Arabic)</dt>
                <dd className="arabic facts-ar" dir="rtl" lang="ar">
                  {company.name_ar}
                </dd>
              </div>
              <div>
                <dt>Legal form</dt>
                <dd>{company.legal_form}</dd>
              </div>
              <div>
                <dt>Share capital</dt>
                <dd className="facts-number">{formatNumber(company.capital)}</dd>
              </div>
              <div className="facts-wide">
                <dt>Activities</dt>
                <dd>
                  <ul className="activity-list">
                    {company.activities.map((activity) => (
                      <li key={activity.code} className="activity">
                        <span className="activity-code mono">{activity.code}</span>
                        {activity.name}
                      </li>
                    ))}
                  </ul>
                </dd>
              </div>
            </dl>
          </section>

          <DecisionSupportCard support={application.decision_support} />

          <section className="card" aria-labelledby="rules-title">
            <header className="card-header">
              <h2 id="rules-title" className="card-title">
                <Icon name="shield" />
                Rule checks
              </h2>
              <span className="card-meta">Deterministic registry rules</span>
            </header>
            <div className="card-body">
              <RuleResults results={application.rule_results} />
            </div>
          </section>

          <section className="shareholders" aria-labelledby="shareholders-title">
            <div className="section-head">
              <h2 id="shareholders-title" className="section-title">
                <Icon name="users" />
                Shareholders
                <span className="section-count">{application.shareholders.length}</span>
              </h2>
              <span className="card-meta">Passport fields read by document AI, compared with the form</span>
            </div>
            {application.shareholders.map((shareholder) => (
              <ShareholderCard key={shareholder.id} shareholder={shareholder} />
            ))}
          </section>

          <RobotTimeline jobs={application.jobs} />
          <AuditTrail entries={application.audit} />
        </div>

        <aside className="detail-aside">
          <div className="detail-sticky">
            <DecisionPanel application={application} onDecide={onDecide} />
            <section className="card record-card" aria-label="Record">
              <dl className="record">
                <div>
                  <dt>Reference</dt>
                  <dd className="mono">{application.reference}</dd>
                </div>
                <div>
                  <dt>ERP number</dt>
                  <dd className="mono">{erp?.number ?? '-'}</dd>
                </div>
                <div>
                  <dt>ERP entered</dt>
                  <dd>
                    <RelativeTime iso={erp?.entered_at} />
                  </dd>
                </div>
                <div>
                  <dt>Read-back verified</dt>
                  <dd>{erp?.verified ? 'Yes' : 'No'}</dd>
                </div>
                <div>
                  <dt>Contact</dt>
                  <dd>
                    <a href={`mailto:${application.contact_email}`}>{application.contact_email}</a>
                  </dd>
                </div>
                <div>
                  <dt>Last update</dt>
                  <dd>
                    <RelativeTime iso={application.updated_at} />
                  </dd>
                </div>
              </dl>
            </section>
          </div>
        </aside>
      </div>
    </>
  )
}
