import type { ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, type ActivityItem, type ApplicationStatus, type Overview } from '../../api'
import { ColumnChart, Legend, Sparkline, SplitBar } from '../../components/Charts'
import { GuillocheBand } from '../../components/Guilloche'
import { Icon, type IconName } from '../../components/Icon'
import { RelativeTime } from '../../components/RelativeTime'
import { SeverityIcon } from '../../components/RuleResults'
import { ErrorBanner } from '../../components/States'
import { confidenceBins, dayLabel } from '../../lib/chart'
import { formatDuration, formatNumber, formatPercent } from '../../lib/format'
import { usePolling } from '../../lib/hooks'
import { CATEGORY_LABEL, CATEGORY_ORDER, RULE_LABEL } from '../../lib/meta'
import './overview.css'

const REFRESH_MS = 10_000
const PERIODS = [7, 14] as const

interface Stage {
  label: string
  hint: string
  icon: IconName
  statuses: ApplicationStatus[]
  robot?: boolean
}

const STAGES: Stage[] = [
  { label: 'Submitted', hint: 'Portal, OCR and rules', icon: 'globe', statuses: ['submitted'] },
  { label: 'Robot entry', hint: 'Typed in and read back', icon: 'bot', statuses: ['queued_for_erp', 'erp_entering'], robot: true },
  { label: 'Registrar review', hint: 'Waiting for a decision', icon: 'inbox', statuses: ['in_review'] },
  { label: 'Write-back', hint: 'Decision going to the ERP', icon: 'repeat', statuses: ['decision_queued'], robot: true },
  { label: 'Closed', hint: 'Approved or rejected', icon: 'checkCircle', statuses: ['approved', 'rejected'] },
]

export function OverviewPage() {
  const [params, setParams] = useSearchParams()
  const requested = Number(params.get('days'))
  const days = PERIODS.find((period) => period === requested) ?? 14
  const { data, error, reload } = usePolling(`overview-${days}`, (signal) => api.overview(days, signal), REFRESH_MS, true)

  const today = new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date())

  return (
    <div className="page overview">
      <section className="hero" aria-labelledby="overview-title">
        <GuillocheBand className="hero-guilloche" />
        <div className="hero-head">
          <div>
            <p className="page-kicker">{today}</p>
            <h1 id="overview-title" className="page-title">
              Registry operations
            </h1>
            <p className="page-subtitle">
              Applications, robot runs and checks over the last {days} days. Updates every {REFRESH_MS / 1000} seconds.
            </p>
          </div>
          <div className="segmented" role="group" aria-label="Period">
            {PERIODS.map((period) => (
              <button
                key={period}
                type="button"
                aria-pressed={period === days}
                className={period === days ? 'is-active' : undefined}
                onClick={() => setParams(period === 14 ? {} : { days: String(period) }, { replace: true })}
              >
                {period} days
              </button>
            ))}
          </div>
        </div>
        <Pipeline counts={data?.status_counts} />
      </section>

      {error && <ErrorBanner error={error} onRetry={reload} />}

      {data ? <Dashboard data={data} /> : !error && <DashboardSkeleton />}
    </div>
  )
}

function Pipeline({ counts }: { counts: Overview['status_counts'] | undefined }) {
  const failed = counts?.erp_failed ?? 0
  return (
    <div className="pipeline-wrap">
      <ol className="pipeline" aria-label="Where applications are right now">
        {STAGES.map((stage, index) => {
          const value = counts ? stage.statuses.reduce((sum, status) => sum + (counts[status] ?? 0), 0) : null
          const active = Boolean(stage.robot && value)
          const filter = stage.statuses.length === 1 ? `?status=${stage.statuses[0]}` : ''
          return (
            <li key={stage.label} className={active ? 'stage is-active' : 'stage'}>
              <Link to={`/queue${filter}`} className="stage-link">
                <span className="stage-icon">
                  <Icon name={stage.icon} size={16} />
                </span>
                <span className="stage-value num">{value === null ? '-' : formatNumber(value)}</span>
                <span className="stage-label">{stage.label}</span>
                <span className="stage-hint">{active ? 'Robots working now' : stage.hint}</span>
              </Link>
              {index < STAGES.length - 1 && <span className="stage-flow" aria-hidden="true" />}
            </li>
          )
        })}
      </ol>
      {failed > 0 && (
        <Link to="/queue?status=erp_failed" className="pipeline-alert">
          <Icon name="alert" size={15} />
          {failed} {failed === 1 ? 'application' : 'applications'} could not be entered into the ERP
          <Icon name="chevronRight" size={14} />
        </Link>
      )}
    </div>
  )
}

function Dashboard({ data }: { data: Overview }) {
  const { kpis, daily } = data
  const decided = kpis.approved + kpis.rejected
  const jobs = daily.reduce(
    (sum, day) => ({
      clean: sum.clean + day.jobs_clean,
      recovered: sum.recovered + day.jobs_recovered,
      failed: sum.failed + day.jobs_failed,
    }),
    { clean: 0, recovered: 0, failed: 0 },
  )
  const finished = jobs.clean + jobs.recovered + jobs.failed
  const todayCount = daily.at(-1)?.submitted ?? 0

  return (
    <>
      <section className="kpis" aria-label="Key figures">
        <Kpi label="Applications" value={formatNumber(kpis.submitted)} note={`${todayCount} today`}>
          <Sparkline values={daily.map((day) => day.submitted)} label="Applications per day" />
        </Kpi>
        <Kpi
          label="Approval rate"
          value={decided ? formatPercent(kpis.approved / decided) : '-'}
          note={`${formatNumber(kpis.approved)} approved, ${formatNumber(kpis.rejected)} rejected`}
        />
        <Kpi
          label="Median time to ERP"
          value={kpis.median_entry_seconds === null ? '-' : formatDuration(kpis.median_entry_seconds * 1000)}
          note="Submission to a verified ERP record"
        />
        <Kpi
          label="Robot first-pass rate"
          value={finished ? formatPercent(jobs.clean / finished) : '-'}
          note={`${formatNumber(jobs.recovered)} jobs recovered on their own`}
          tone="brand"
        />
      </section>

      <div className="board">
        <section className="card panel panel-throughput" aria-labelledby="throughput-title">
          <PanelHead id="throughput-title" title="Decisions per day" icon="overview">
            <Legend
              items={[
                { label: 'Approved', color: 'var(--chart-3)' },
                { label: 'Rejected', color: 'var(--chart-5)' },
                { label: 'Submitted', color: 'var(--chart-1)', line: true },
              ]}
            />
          </PanelHead>
          <div className="panel-body">
            <ColumnChart
              label="Registrar decisions per day, with submissions"
              height={262}
              series={[
                { label: 'Approved', color: 'var(--chart-3)' },
                { label: 'Rejected', color: 'var(--chart-5)' },
              ]}
              line={{ label: 'Submitted', color: 'var(--chart-1)', values: daily.map((day) => day.submitted) }}
              columns={daily.map((day) => {
                const label = dayLabel(day.day)
                return { key: day.day, label: label.short, title: label.long, values: [day.approved, day.rejected] }
              })}
            />
          </div>
        </section>

        <section className="card panel panel-robots" aria-labelledby="robots-title">
          <PanelHead id="robots-title" title="Robot runs" icon="bot" link={{ to: '/robots', label: 'Live view' }} />
          <div className="panel-body">
            <Legend
              items={[
                { label: 'First pass', color: 'var(--chart-1)' },
                { label: 'Recovered', color: 'var(--chart-4)' },
                { label: 'Failed', color: 'var(--chart-5)' },
              ]}
            />
            <ColumnChart
              label="Robot jobs per day by outcome"
              height={168}
              series={[
                { label: 'First pass', color: 'var(--chart-1)' },
                { label: 'Recovered', color: 'var(--chart-4)' },
                { label: 'Failed', color: 'var(--chart-5)' },
              ]}
              columns={daily.map((day) => {
                const label = dayLabel(day.day)
                return {
                  key: day.day,
                  label: label.short,
                  title: label.long,
                  values: [day.jobs_clean, day.jobs_recovered, day.jobs_failed],
                }
              })}
            />
            <dl className="recoveries">
              <Recovery icon="refresh" label="Busy-page retries" value={kpis.retries} />
              <Recovery icon="key" label="Session re-logins" value={kpis.relogins} />
              <Recovery icon="database" label="Resumed from checkpoint" value={kpis.resumed} />
              <Recovery icon="scan" label="Read-back checks" value={kpis.read_backs} />
            </dl>
          </div>
        </section>

        <RulesPanel data={data} />
        <OcrPanel data={data} />
        <ActivityPanel items={data.activity} />
      </div>
    </>
  )
}

function Kpi({
  label,
  value,
  note,
  tone,
  children,
}: {
  label: string
  value: string
  note: string
  tone?: 'brand'
  children?: ReactNode
}) {
  return (
    <div className={tone ? `kpi kpi-${tone}` : 'kpi'}>
      <span className="kpi-label">{label}</span>
      <span className="kpi-value num">{value}</span>
      <span className="kpi-note">{note}</span>
      {children && <span className="kpi-spark">{children}</span>}
    </div>
  )
}

function PanelHead({
  id,
  title,
  icon,
  link,
  children,
}: {
  id: string
  title: string
  icon: IconName
  link?: { to: string; label: string }
  children?: ReactNode
}) {
  return (
    <header className="panel-head">
      <h2 id={id} className="card-title">
        <Icon name={icon} />
        {title}
      </h2>
      {children}
      {link && (
        <Link to={link.to} className="panel-link">
          {link.label}
          <Icon name="chevronRight" size={14} />
        </Link>
      )}
    </header>
  )
}

function Recovery({ icon, label, value }: { icon: IconName; label: string; value: number }) {
  return (
    <div className="recovery">
      <dt>
        <Icon name={icon} size={14} />
        {label}
      </dt>
      <dd className="num">{formatNumber(value)}</dd>
    </div>
  )
}

function RulesPanel({ data }: { data: Overview }) {
  const maxIssue = Math.max(1, ...data.top_issues.map((issue) => issue.n))
  return (
    <section className="card panel panel-rules" aria-labelledby="rules-title">
      <PanelHead id="rules-title" title="Rule outcomes" icon="shield">
        <Legend
          items={[
            { label: 'Pass', color: 'var(--ok-fill)' },
            { label: 'Warn', color: 'var(--warn-fill)' },
            { label: 'Fail', color: 'var(--fail-fill)' },
          ]}
        />
      </PanelHead>
      <div className="panel-body">
        <ul className="rule-mix">
          {CATEGORY_ORDER.map((category) => {
            const counts = data.rules[category] ?? { pass: 0, warn: 0, fail: 0 }
            return (
              <li key={category}>
                <span className="rule-mix-label">{CATEGORY_LABEL[category]}</span>
                <SplitBar
                  label={CATEGORY_LABEL[category]}
                  parts={[
                    { label: 'pass', color: 'var(--ok-fill)', value: counts.pass },
                    { label: 'warn', color: 'var(--warn-fill)', value: counts.warn },
                    { label: 'fail', color: 'var(--fail-fill)', value: counts.fail },
                  ]}
                />
                <span className="rule-mix-flags num">
                  {counts.warn > 0 && <span className="is-warn">{counts.warn}</span>}
                  {counts.fail > 0 && <span className="is-fail">{counts.fail}</span>}
                  {counts.fail + counts.warn === 0 && <span className="is-ok">clean</span>}
                </span>
              </li>
            )
          })}
        </ul>
        <h3 className="panel-subhead">Most common findings</h3>
        {data.top_issues.length === 0 ? (
          <p className="panel-empty">No warnings or failures in this period.</p>
        ) : (
          <ol className="issues">
            {data.top_issues.map((issue) => (
              <li key={issue.code}>
                <SeverityIcon severity={issue.severity} size={14} />
                <span className="issue-label truncate" title={issue.code}>
                  {RULE_LABEL[issue.code] ?? issue.code}
                </span>
                <span className="issue-bar" aria-hidden="true">
                  <span
                    className={`issue-fill is-${issue.severity}`}
                    style={{ width: `${(issue.n / maxIssue) * 100}%` }}
                  />
                </span>
                <span className="issue-count num">{issue.n}</span>
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  )
}

function OcrPanel({ data }: { data: Overview }) {
  const bins = confidenceBins(data.ocr.bins)
  const fields = bins.reduce((sum, bin) => sum + bin.count, 0)
  const trusted = bins.filter((bin) => bin.from >= 0.9).reduce((sum, bin) => sum + bin.count, 0)
  return (
    <section className="card panel panel-ocr" aria-labelledby="ocr-title">
      <PanelHead id="ocr-title" title="Passport OCR confidence" icon="scan" />
      <div className="panel-body">
        <dl className="ocr-stats">
          <div>
            <dt>Passports read</dt>
            <dd className="num">{formatNumber(data.ocr.documents)}</dd>
          </div>
          <div>
            <dt>Fields trusted</dt>
            <dd className="num">{fields ? formatPercent(trusted / fields) : '-'}</dd>
          </div>
          <div>
            <dt>MRZ checks valid</dt>
            <dd className="num">{data.ocr.documents ? formatPercent(data.ocr.mrz_valid / data.ocr.documents) : '-'}</dd>
          </div>
        </dl>
        <ColumnChart
          label="Passport fields by OCR confidence"
          height={212}
          breakTall
          series={[
            { label: 'Check by hand', color: 'var(--fail-fill)' },
            { label: 'Worth a glance', color: 'var(--warn-fill)' },
            { label: 'Trusted', color: 'var(--chart-1)' },
          ]}
          markers={[
            { before: 6, label: '.75' },
            { before: 9, label: '.90' },
          ]}
          columns={bins.map((bin) => {
            const level = bin.from >= 0.9 ? 2 : bin.from >= 0.75 ? 1 : 0
            const values = [0, 0, 0]
            values[level] = bin.count
            const title =
              bin.from === 0 ? 'Below 0.50' : `${bin.from.toFixed(2)} to ${Math.min(1, bin.to).toFixed(2)}`
            return { key: String(bin.from), label: bin.label, title, values }
          })}
        />
      </div>
    </section>
  )
}

const ACTIVITY: Record<string, { icon: IconName; text: (item: ActivityItem) => string; tone: string }> = {
  'application.submitted': { icon: 'globe', text: () => 'Submitted through the portal', tone: 'neutral' },
  'erp.record_verified': { icon: 'bot', text: (item) => `Entered and verified in the ERP by ${item.actor}`, tone: 'brand' },
  'erp.existing_record_reused': { icon: 'database', text: (item) => `${item.actor} resumed an existing ERP record`, tone: 'brand' },
  'registrar.decision': {
    icon: 'gavel',
    text: (item) => (item.details.decision === 'reject' ? 'Rejected by the registrar' : 'Approved by the registrar'),
    tone: 'neutral',
  },
  'erp.decision_recorded': { icon: 'repeat', text: (item) => `Decision written to the ERP by ${item.actor}`, tone: 'ok' },
  'erp.job_failed': { icon: 'alert', text: () => 'ERP entry failed', tone: 'fail' },
}

function ActivityPanel({ items }: { items: ActivityItem[] }) {
  return (
    <section className="card panel panel-activity" aria-labelledby="activity-title">
      <PanelHead id="activity-title" title="Latest activity" icon="activity" link={{ to: '/queue', label: 'Queue' }} />
      {items.length === 0 ? (
        <p className="panel-empty panel-body">Nothing has happened yet.</p>
      ) : (
        <ol className="activity">
          {items.map((item) => {
            const meta = ACTIVITY[item.action] ?? { icon: 'clock' as IconName, text: () => item.action, tone: 'neutral' }
            return (
              <li key={item.id} className="activity-item">
                <span className={`activity-icon is-${meta.tone}`}>
                  <Icon name={meta.icon} size={14} />
                </span>
                <span className="activity-text">
                  {item.application_id ? (
                    <Link to={`/applications/${item.application_id}`} className="activity-company truncate">
                      {item.company_name_en ?? item.reference}
                    </Link>
                  ) : (
                    <span className="activity-company">System</span>
                  )}
                  <span className="activity-what">{meta.text(item)}</span>
                </span>
                <RelativeTime iso={item.at} className="activity-time" />
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}

function DashboardSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading dashboard">
      <div className="kpis">
        {Array.from({ length: 4 }, (_, index) => (
          <div key={index} className="kpi">
            <span className="skeleton" style={{ width: '40%' }} />
            <span className="skeleton skeleton-lg" style={{ width: '55%' }} />
            <span className="skeleton" style={{ width: '70%' }} />
          </div>
        ))}
      </div>
      <div className="board">
        {['panel-throughput', 'panel-robots', 'panel-rules', 'panel-ocr', 'panel-activity'].map((name) => (
          <div key={name} className={`card panel ${name} panel-skeleton`} />
        ))}
      </div>
    </div>
  )
}
