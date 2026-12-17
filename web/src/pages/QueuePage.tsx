import { useState, type MouseEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { api, type ApplicationSummary, type RuleCounts } from '../api'
import { RecommendationChip, StatusChip } from '../components/Chip'
import { ConfidenceBar } from '../components/ConfidenceBar'
import { Icon } from '../components/Icon'
import { RelativeTime } from '../components/RelativeTime'
import { EmptyState, ErrorBanner, SkeletonRows } from '../components/States'
import { useDebouncedValue, usePolling } from '../lib/hooks'
import { STATUS_META, STATUS_ORDER } from '../lib/meta'
import './QueuePage.css'

const REFRESH_MS = 3000
const COLUMNS = 7

export function QueuePage() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const status = params.get('status') ?? ''
  const [query, setQuery] = useState('')
  const q = useDebouncedValue(query.trim(), 250)

  const { data, error, loading, reload } = usePolling(
    `${status}|${q}`,
    (signal) => api.listApplications({ status, q }, signal),
    REFRESH_MS,
    true,
  )

  const counts = data?.counts ?? {}
  const total = Object.values(counts).reduce((sum, value) => sum + (value ?? 0), 0)
  const visibleStatuses = STATUS_ORDER.filter(
    (value) => value === 'in_review' || value === status || (counts[value] ?? 0) > 0,
  )

  const selectStatus = (value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set('status', value)
    else next.delete('status')
    setParams(next, { replace: true })
  }

  const openRow = (event: MouseEvent<HTMLTableRowElement>, item: ApplicationSummary) => {
    // Links inside the row handle their own clicks (and modifier keys).
    if ((event.target as HTMLElement).closest('a')) return
    navigate(`/applications/${item.id}`)
  }

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1 className="page-title">Review queue</h1>
          <p className="page-subtitle">
            Every application here was typed into the legacy ERP by a robot and read back. Rules and document AI have
            done the first pass; the decision is yours.
          </p>
        </div>
        <span className="live-indicator" title={`Refreshes every ${REFRESH_MS / 1000}s`}>
          <span className="dot is-live" aria-hidden="true" />
          Live
        </span>
      </header>

      {error && <ErrorBanner error={error} onRetry={reload} />}

      <div className="card queue-card">
        <div className="queue-toolbar">
          <div className="filter-tabs" role="tablist" aria-label="Filter by status">
            <FilterTab label="All" count={total} active={status === ''} onSelect={() => selectStatus('')} />
            {visibleStatuses.map((value) => (
              <FilterTab
                key={value}
                label={STATUS_META[value].label}
                count={counts[value] ?? 0}
                active={status === value}
                onSelect={() => selectStatus(value)}
              />
            ))}
          </div>
          <label className="search">
            <Icon name="search" size={15} />
            <span className="visually-hidden">Search applications</span>
            <input
              type="search"
              className="search-input"
              placeholder="Reference, company or ERP number"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
        </div>

        <div className="table-wrap">
          <table className="table queue-table">
            <thead>
              <tr>
                <th>Company</th>
                <th>Status</th>
                <th>Rule checks</th>
                <th>Lowest OCR confidence</th>
                <th>AI suggests</th>
                <th>ERP number</th>
                <th className="is-num">Updated</th>
              </tr>
            </thead>
            <tbody>
              {loading && <SkeletonRows rows={8} columns={COLUMNS} />}
              {data?.items.map((item) => (
                <tr key={item.id} className="is-clickable" data-testid="queue-row" onClick={(event) => openRow(event, item)}>
                  <td className="queue-company">
                    <Link to={`/applications/${item.id}`} className="row-link queue-company-en truncate" title={item.company_name_en}>
                      {item.company_name_en}
                    </Link>
                    <span className="queue-meta">
                      <span className="mono">{item.reference}</span>
                      <span className="queue-ar arabic truncate" dir="rtl" lang="ar" title={item.company_name_ar}>
                        {item.company_name_ar}
                      </span>
                    </span>
                  </td>
                  <td>
                    <StatusChip status={item.status} />
                  </td>
                  <td>
                    <RuleSummary counts={item.rule_counts} />
                  </td>
                  <td>
                    {item.min_confidence === null ? (
                      <span className="subtle">-</span>
                    ) : (
                      <ConfidenceBar value={item.min_confidence} label="Lowest field confidence" compact />
                    )}
                  </td>
                  <td>
                    {item.recommendation ? (
                      <RecommendationChip recommendation={item.recommendation} />
                    ) : (
                      <span className="subtle">-</span>
                    )}
                  </td>
                  <td>{item.erp_number ? <span className="mono queue-erp">{item.erp_number}</span> : <span className="subtle">-</span>}</td>
                  <td className="is-num queue-updated">
                    <RelativeTime iso={item.updated_at} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {data && data.items.length === 0 && (
          <EmptyState title={q || status ? 'No matching applications' : 'The queue is empty'}>
            {q || status ? (
              <>Try another status or search term.</>
            ) : (
              <>
                New submissions from the <Link to="/portal">customer portal</Link> appear here once a robot has entered
                them into the ERP.
              </>
            )}
          </EmptyState>
        )}
      </div>
    </div>
  )
}

/** "2 fail, 1 warn" next to a tiny pass/warn/fail bar. */
function RuleSummary({ counts }: { counts: RuleCounts }) {
  const total = counts.pass + counts.warn + counts.fail
  if (total === 0) return <span className="subtle">Pending</span>
  const parts = [
    counts.fail > 0 && <span key="fail" className="is-fail">{counts.fail} fail</span>,
    counts.warn > 0 && <span key="warn" className="is-warn">{counts.warn} warn</span>,
  ].filter(Boolean)
  return (
    <span className="rule-summary-cell" aria-label={`${counts.fail} failed, ${counts.warn} warnings, ${counts.pass} passed`}>
      <span className="rule-mini" aria-hidden="true">
        {(['fail', 'warn', 'pass'] as const).map((severity) =>
          counts[severity] > 0 ? <span key={severity} className={`is-${severity}`} style={{ flexGrow: counts[severity] }} /> : null,
        )}
      </span>
      <span className="rule-summary-text" aria-hidden="true">
        {parts.length > 0 ? parts : <span className="is-pass">All {counts.pass} passed</span>}
      </span>
    </span>
  )
}

function FilterTab({
  label,
  count,
  active,
  onSelect,
}: {
  label: string
  count: number
  active: boolean
  onSelect: () => void
}) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      className={active ? 'filter-tab is-active' : 'filter-tab'}
      onClick={onSelect}
    >
      {label}
      <span className="filter-count">{count}</span>
    </button>
  )
}
