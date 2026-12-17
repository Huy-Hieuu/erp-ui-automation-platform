import { describe, expect, it } from 'vitest'
import { formatDuration, relativeTime } from './format'

describe('relativeTime', () => {
  const now = Date.parse('2026-03-10T12:00:00Z')

  it.each([
    ['2026-03-10T11:59:50Z', 'just now'],
    ['2026-03-10T11:59:15Z', '45s ago'],
    ['2026-03-10T11:58:00Z', '2m ago'],
    ['2026-03-10T09:00:00Z', '3h ago'],
    ['2026-03-08T12:00:00Z', '2d ago'],
    ['2026-03-10T12:00:30Z', 'just now'],
  ])('formats %s as %s', (iso, expected) => {
    expect(relativeTime(iso, now)).toBe(expected)
  })

  it('falls back to a short date after a week', () => {
    expect(relativeTime('2026-02-01T12:00:00Z', now)).toMatch(/Feb/)
  })
})

describe('formatDuration', () => {
  it.each([
    [412, '412 ms'],
    [1430, '1.4 s'],
    [125_000, '2m 5s'],
  ])('formats %d ms as %s', (ms, expected) => {
    expect(formatDuration(ms)).toBe(expected)
  })
})
