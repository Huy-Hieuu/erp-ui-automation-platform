import { useState, type MouseEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { api, type ApplicationSummary, type Severity } from '../api'
import { RecommendationChip, StatusChip } from '../components/Chip'
import { ConfidenceBar } from '../components/ConfidenceBar'
import { Icon } from '../components/Icon'
import { RelativeTime } from '../components/RelativeTime'
import { SeverityIcon } from '../components/RuleResults'
import { EmptyState, ErrorBanner, SkeletonRows } from '../components/States'
import { useDebouncedValue, usePolling } from '../lib/hooks'
import { STATUS_META, STATUS_ORDER } from '../lib/meta'
import './QueuePage.css'

const REFRESH_MS = 3000
const COLUMNS = 8

const SEVERITY_SUMMARY: Record<Severity, string> = {
  pass: 'All passed',
  warn: 'Warnings',
  fail: 'Failures',
}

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
    // The reference cell is a real link; let it handle its own clicks.
    if ((event.target as HTMLElement).closest('a')) return
    navigate(`/applications/${item.id}`)
  }

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1 className="page-title">Review queue</h1>
          <p className="page-subtitle">
            Applications entered into the legacy ERP by the robots, checked by rules and document AI, waiting for a
            registrar decision.
          </p>
        </div>
        <div className="queue-header-actions">
          <label className="search">
            <Icon name="search" size={15} />
            <span className="visually-hidden">Search applications</span>
            <input
              type="search"
              className="search-input"
              placeholder="Search reference, company or ERP number"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <span className="live-indicator" title={`Refreshes every ${REFRESH_MS / 1000}s`}>
            <span className="live-dot" aria-hidden="true" />
            Live
          </span>
        </div>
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
        </div>

        <div className="table-wrap">
          <table className="table queue-table">
            <thead>
              <tr>
                <th>Reference</th>
                <th>Company</th>
                <th>Status</th>
                <th>Checks</th>
                <th>Min OCR confidence</th>
                <th>AI suggests</th>
                <th>ERP number</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {loading && <SkeletonRows rows={6} columns={COLUMNS} />}
              {data?.items.map((item) => (
                <tr key={item.id} className="is-clickable" data-testid="queue-row" onClick={(event) => openRow(event, item)}>
                  <td>
                    <Link to={`/applications/${item.id}`} className="row-link mono">
                      {item.reference}
                    </Link>
                    <div className="queue-sub">
                      {item.shareholder_count} {item.shareholder_count === 1 ? 'shareholder' : 'shareholders'}
                    </div>
                  </td>
                  <td className="queue-company">
                    <div className="queue-company-en">{item.company_name_en}</div>
                    <div className="queue-company-ar arabic" dir="rtl" lang="ar">
                      {item.company_name_ar}
                    </div>
                  </td>
                  <td>
                    <StatusChip status={item.status} />
                  </td>
                  <td>
                    {item.worst_severity ? (
                      <span className="queue-severity">
                        <SeverityIcon severity={item.worst_severity} size={15} />
                        {SEVERITY_SUMMARY[item.worst_severity]}
                      </span>
                    ) : (
                      <span className="subtle">Pending</span>
                    )}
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
                  <td>{item.erp_number ? <span className="mono">{item.erp_number}</span> : <span className="subtle">-</span>}</td>
                  <td className="queue-updated">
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

