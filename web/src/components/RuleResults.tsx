import type { RuleCategory, RuleResult, Severity } from '../api'
import { CATEGORY_LABEL, CATEGORY_ORDER, SEVERITY_META } from '../lib/meta'
import { Icon, type IconName } from './Icon'
import './RuleResults.css'

const SEVERITY_ICON: Record<Severity, IconName> = { pass: 'checkCircle', warn: 'alert', fail: 'xCircle' }

export function SeverityIcon({ severity, size = 16 }: { severity: Severity; size?: number }) {
  return (
    <span className={`severity-icon severity-${severity}`} role="img" aria-label={SEVERITY_META[severity].label}>
      <Icon name={SEVERITY_ICON[severity]} size={size} strokeWidth={2} />
    </span>
  )
}

export function worstSeverity(results: RuleResult[]): Severity | null {
  let worst: Severity | null = null
  for (const result of results) {
    if (worst === null || SEVERITY_META[result.severity].rank < SEVERITY_META[worst].rank) worst = result.severity
  }
  return worst
}

export interface RuleGroup {
  category: RuleCategory
  results: RuleResult[]
  worst: Severity
}

/** Groups by category in a fixed order; within a group failures come first, then warnings, then passes. */
export function groupRuleResults(results: RuleResult[]): RuleGroup[] {
  const byCategory = new Map<RuleCategory, RuleResult[]>()
  for (const result of results) {
    const bucket = byCategory.get(result.category)
    if (bucket) bucket.push(result)
    else byCategory.set(result.category, [result])
  }
  const known = CATEGORY_ORDER.filter((category) => byCategory.has(category))
  const unknown = [...byCategory.keys()].filter((category) => !CATEGORY_ORDER.includes(category))
  return [...known, ...unknown].map((category) => {
    const sorted = [...(byCategory.get(category) ?? [])].sort(
      (a, b) => SEVERITY_META[a.severity].rank - SEVERITY_META[b.severity].rank,
    )
    return { category, results: sorted, worst: sorted[0]?.severity ?? 'pass' }
  })
}

export function RuleList({ results }: { results: RuleResult[] }) {
  return (
    <ul className="rule-list">
      {results.map((result, index) => (
        <li key={`${result.code}-${index}`} className="rule-item" data-severity={result.severity}>
          <SeverityIcon severity={result.severity} />
          <div className="rule-text">
            <span className="rule-message">{result.message}</span>
            <span className="rule-code mono">
              <span>{result.code}</span>
              {result.field && <span title="Form field">{result.field}</span>}
            </span>
          </div>
        </li>
      ))}
    </ul>
  )
}

export function RuleResults({ results }: { results: RuleResult[] }) {
  if (results.length === 0) {
    return <p className="rule-empty">No rule checks have run for this application yet.</p>
  }
  const counts = { fail: 0, warn: 0, pass: 0 }
  for (const result of results) counts[result.severity] += 1

  return (
    <div className="rule-results">
      <div className="rule-summary" aria-label="Rule check summary">
        <span className="rule-count" data-severity="fail">
          <SeverityIcon severity="fail" size={14} /> {counts.fail} failed
        </span>
        <span className="rule-count" data-severity="warn">
          <SeverityIcon severity="warn" size={14} /> {counts.warn} {counts.warn === 1 ? 'warning' : 'warnings'}
        </span>
        <span className="rule-count" data-severity="pass">
          <SeverityIcon severity="pass" size={14} /> {counts.pass} passed
        </span>
      </div>
      {groupRuleResults(results).map((group) => (
        <section key={group.category} className="rule-group" aria-labelledby={`rules-${group.category}`}>
          <h4 id={`rules-${group.category}`} className="rule-group-title" data-severity={group.worst}>
            <SeverityIcon severity={group.worst} size={14} />
            {CATEGORY_LABEL[group.category] ?? group.category}
            <span className="rule-group-count">{group.results.length}</span>
          </h4>
          <RuleList results={group.results} />
        </section>
      ))}
    </div>
  )
}
