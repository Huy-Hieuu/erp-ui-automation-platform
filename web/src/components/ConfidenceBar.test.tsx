import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ConfidenceBar, confidenceLevel } from './ConfidenceBar'

describe('confidenceLevel', () => {
  it.each([
    [1, 'high'],
    [0.9, 'high'],
    [0.8999, 'medium'],
    [0.75, 'medium'],
    [0.7499, 'low'],
    [0, 'low'],
  ])('maps %f to %s', (value, level) => {
    expect(confidenceLevel(value)).toBe(level)
  })
})

describe('ConfidenceBar', () => {
  it.each([
    [0.97, 'high', '97%'],
    [0.82, 'medium', '82%'],
    [0.41, 'low', '41%'],
  ])('renders %f as a %s bar labelled %s', (value, level, label) => {
    const { container } = render(<ConfidenceBar value={value} label="Passport no." />)
    expect(container.firstElementChild).toHaveAttribute('data-level', level)
    expect(screen.getByText(label)).toBeInTheDocument()
    const meter = screen.getByRole('meter', { name: 'Passport no.' })
    expect(meter).toHaveAttribute('aria-valuenow', String(Math.round(value * 100)))
  })

  it('clamps out of range values instead of overflowing the track', () => {
    render(<ConfidenceBar value={1.4} />)
    expect(screen.getByText('100%')).toBeInTheDocument()
    expect(screen.getByRole('meter')).toHaveAttribute('aria-valuenow', '100')
  })
})
