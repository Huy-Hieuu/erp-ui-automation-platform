import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { RuleResult } from '../api'
import { groupRuleResults, RuleResults, worstSeverity } from './RuleResults'

const rule = (overrides: Partial<RuleResult>): RuleResult => ({
  code: 'x.rule',
  category: 'name',
  severity: 'pass',
  message: 'ok',
  field: null,
  ...overrides,
})

const results: RuleResult[] = [
  rule({ code: 'capital.minimum', category: 'capital', severity: 'pass', message: 'Capital meets the minimum' }),
  rule({ code: 'name.suffix', category: 'name', severity: 'pass', message: 'Name ends with the legal form suffix' }),
  rule({ code: 'document.expiry', category: 'document', severity: 'fail', message: 'Passport expired', field: 'passport_expiry' }),
  rule({ code: 'name.similar', category: 'name', severity: 'warn', message: 'Similar to an existing company' }),
  rule({ code: 'name.reserved', category: 'name', severity: 'fail', message: 'Contains a reserved word' }),
  rule({ code: 'document.mrz', category: 'document', severity: 'pass', message: 'MRZ check digits valid' }),
]

describe('groupRuleResults', () => {
  it('orders groups by category and items by severity, worst first', () => {
    const groups = groupRuleResults(results)
    expect(groups.map((group) => group.category)).toEqual(['name', 'document', 'capital'])
    expect(groups[0]?.results.map((result) => result.severity)).toEqual(['fail', 'warn', 'pass'])
    expect(groups.map((group) => group.worst)).toEqual(['fail', 'fail', 'pass'])
  })

  it('reports the worst severity overall', () => {
    expect(worstSeverity(results)).toBe('fail')
    expect(worstSeverity(results.filter((result) => result.severity === 'pass'))).toBe('pass')
    expect(worstSeverity([])).toBeNull()
  })
})

describe('RuleResults', () => {
  it('renders a summary and one labelled section per category', () => {
    render(<RuleResults results={results} />)

    expect(screen.getByText(/2 failed/)).toBeInTheDocument()
    expect(screen.getByText(/1 warning$/)).toBeInTheDocument()
    expect(screen.getByText(/3 passed/)).toBeInTheDocument()

    const nameGroup = screen.getByRole('region', { name: /Company name/ })
    const items = within(nameGroup).getAllByRole('listitem')
    expect(items.map((item) => item.getAttribute('data-severity'))).toEqual(['fail', 'warn', 'pass'])
    expect(within(items[0]!).getByRole('img', { name: 'Fail' })).toBeInTheDocument()
    expect(within(items[1]!).getByRole('img', { name: 'Warning' })).toBeInTheDocument()
    expect(within(items[0]!).getByText('Contains a reserved word')).toBeInTheDocument()

    const documentGroup = screen.getByRole('region', { name: /Documents/ })
    expect(within(documentGroup).getByText(/passport_expiry/)).toBeInTheDocument()

    expect(screen.queryByRole('region', { name: /Activities/ })).not.toBeInTheDocument()
  })

  it('explains when no checks have run', () => {
    render(<RuleResults results={[]} />)
    expect(screen.getByText(/No rule checks have run/)).toBeInTheDocument()
  })
})
