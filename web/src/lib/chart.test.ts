import { describe, expect, it } from 'vitest'
import { axisCeiling, confidenceBins, dayLabel, labelStride, niceScale } from './chart'

describe('niceScale', () => {
  it('covers the value with round steps', () => {
    expect(niceScale(9)).toEqual({ max: 10, step: 5, ticks: [0, 5, 10] })
    expect(niceScale(17)).toEqual({ max: 20, step: 5, ticks: [0, 5, 10, 15, 20] })
    expect(niceScale(1123).max).toBeGreaterThanOrEqual(1123)
  })

  it('never uses fractional steps for counts', () => {
    expect(niceScale(2).step).toBe(1)
  })

  it('draws an empty axis for zero data', () => {
    expect(niceScale(0)).toEqual({ max: 4, step: 1, ticks: [0, 1, 2, 3, 4] })
  })
})

describe('axisCeiling', () => {
  it('breaks a column that dwarfs the runner-up', () => {
    expect(axisCeiling([3, 6, 32, 1116])).toEqual({ ceiling: 32 * 1.4, broken: 3 })
  })

  it('keeps a linear axis for comparable columns', () => {
    expect(axisCeiling([5, 9, 7])).toEqual({ ceiling: 9, broken: null })
    expect(axisCeiling([0, 0, 12])).toEqual({ ceiling: 12, broken: null })
  })
})

describe('labelStride', () => {
  it('skips labels that would collide', () => {
    expect(labelStride(14, 640)).toBe(2)
    expect(labelStride(7, 640)).toBe(1)
  })
})

describe('confidenceBins', () => {
  it('maps the API bins to labelled ranges', () => {
    const bins = confidenceBins([1, 0, 0, 0, 0, 0, 0, 0, 2, 3, 40])
    expect(bins[0]).toEqual({ label: '<.50', from: 0, to: 0.5, count: 1 })
    expect(bins[8]?.label).toBe('.85')
    expect(bins[10]).toMatchObject({ label: '.95', count: 40 })
    expect(bins[10]?.to).toBeCloseTo(1)
  })
})

describe('dayLabel', () => {
  it('formats ISO days without timezone drift', () => {
    expect(dayLabel('2026-12-08')).toEqual({ short: '8 Dec', long: 'Tue 8 Dec' })
  })
})
