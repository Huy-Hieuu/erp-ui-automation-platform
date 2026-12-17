/** Axis maths and data shaping for the hand-rolled SVG charts. */

export interface Scale {
  max: number
  step: number
  ticks: number[]
}

/** A "nice" axis (steps of 1, 2 or 5 x 10^n) that covers `value` with about `count` ticks. */
export function niceScale(value: number, count = 4): Scale {
  if (!(value > 0)) return { max: count, step: 1, ticks: Array.from({ length: count + 1 }, (_, i) => i) }
  const raw = value / count
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const residual = raw / magnitude
  const step = Math.max(1, (residual > 5 ? 10 : residual > 2 ? 5 : residual > 1 ? 2 : 1) * magnitude)
  const max = Math.ceil(value / step) * step
  const ticks = []
  for (let tick = 0; tick <= max + step / 2; tick += step) ticks.push(Math.round(tick * 1e6) / 1e6)
  return { max, step, ticks }
}

/**
 * When one column dwarfs the rest (OCR confidence piles up at 1.00), a linear axis flattens
 * everything else to nothing. Cap the axis just above the runner-up and mark the tall column
 * as broken instead. Returns the value the axis should cover.
 */
export function axisCeiling(totals: number[], ratio = 3): { ceiling: number; broken: number | null } {
  const sorted = [...totals].sort((a, b) => b - a)
  const top = sorted[0] ?? 0
  const second = sorted[1] ?? 0
  if (second > 0 && top > second * ratio) {
    return { ceiling: second * 1.4, broken: totals.indexOf(top) }
  }
  return { ceiling: top, broken: null }
}

/** Every n-th label so x-axis labels never collide at the given width. */
export function labelStride(count: number, width: number, minSpacing = 46): number {
  if (count <= 1 || width <= 0) return 1
  return Math.max(1, Math.ceil((count * minSpacing) / width))
}

export interface ConfidenceBin {
  label: string
  from: number
  to: number
  count: number
}

/** API bins: index 0 is everything below 0.50, then ten 0.05-wide bins up to 1.00. */
export function confidenceBins(bins: number[]): ConfidenceBin[] {
  return bins.map((count, index) => {
    if (index === 0) return { label: '<.50', from: 0, to: 0.5, count }
    const from = 0.5 + (index - 1) * 0.05
    const to = from + 0.05
    return { label: from.toFixed(2).replace(/^0/, ''), from, to, count }
  })
}

const dayFormatter = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })
const weekdayFormatter = new Intl.DateTimeFormat('en-GB', { weekday: 'short', timeZone: 'UTC' })

/** "2026-12-08" -> { short: "8 Dec", long: "Tue 8 Dec" } */
export function dayLabel(iso: string): { short: string; long: string } {
  const date = new Date(`${iso}T00:00:00Z`)
  if (Number.isNaN(date.getTime())) return { short: iso, long: iso }
  const short = dayFormatter.format(date)
  return { short, long: `${weekdayFormatter.format(date)} ${short}` }
}
