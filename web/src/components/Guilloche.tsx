/**
 * Guilloche line work, the fine interlaced pattern printed on passports and certificates.
 * It is the one decorative signature of the app: the brand mark, the overview header and
 * the portal header. Paths are computed once at module load.
 */

function hypotrochoid(R: number, r: number, d: number, scale: number, rotate = 0): string {
  // Closes after r / gcd(R, r) turns of the rolling circle.
  const gcd = (a: number, b: number): number => (b === 0 ? a : gcd(b, a % b))
  const turns = r / gcd(R, r)
  const steps = 720
  let path = ''
  for (let i = 0; i <= steps; i += 1) {
    const t = (i / steps) * Math.PI * 2 * turns
    const x = (R - r) * Math.cos(t) + d * Math.cos(((R - r) / r) * t)
    const y = (R - r) * Math.sin(t) - d * Math.sin(((R - r) / r) * t)
    const cos = Math.cos(rotate)
    const sin = Math.sin(rotate)
    const px = 12 + scale * (x * cos - y * sin)
    const py = 12 + scale * (x * sin + y * cos)
    path += `${i === 0 ? 'M' : 'L'}${px.toFixed(2)} ${py.toFixed(2)}`
  }
  return path
}

const MARK_OUTER = hypotrochoid(10, 7, 5.6, 9.6 / 8.6)
const MARK_INNER = hypotrochoid(10, 7, 3.2, 6.4 / 6.2, Math.PI / 10)

/** The Registry Desk seal. Inherits its color from the parent. */
export function BrandMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false">
      <circle cx="12" cy="12" r="11.25" stroke="currentColor" strokeWidth="1.1" opacity="0.9" />
      <path d={MARK_OUTER} stroke="currentColor" strokeWidth="0.55" opacity="0.85" />
      <path d={MARK_INNER} stroke="currentColor" strokeWidth="0.5" opacity="0.6" />
      <circle cx="12" cy="12" r="1.6" fill="currentColor" />
    </svg>
  )
}

const BAND_WIDTH = 1200
const BAND_HEIGHT = 220

function wave(index: number, count: number): string {
  const phase = (index / count) * Math.PI * 2
  const mid = BAND_HEIGHT / 2
  let path = ''
  for (let x = 0; x <= BAND_WIDTH; x += 6) {
    const u = (x / BAND_WIDTH) * Math.PI * 2
    const y =
      mid +
      Math.sin(u * 3 + phase) * 46 +
      Math.sin(u * 7 - phase * 2) * 16 +
      Math.cos(u * 1.5 + phase / 2) * 22
    path += `${x === 0 ? 'M' : 'L'}${x} ${y.toFixed(1)}`
  }
  return path
}

const BAND_LINES = Array.from({ length: 22 }, (_, index) => wave(index, 22))

/** A horizontal band of interlaced waves, stretched to fill its container. */
export function GuillocheBand({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox={`0 0 ${BAND_WIDTH} ${BAND_HEIGHT}`}
      preserveAspectRatio="none"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      {BAND_LINES.map((d, index) => (
        <path key={index} d={d} stroke="currentColor" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      ))}
    </svg>
  )
}
