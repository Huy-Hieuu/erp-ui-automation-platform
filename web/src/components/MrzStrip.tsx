import './MrzStrip.css'

/** Positions of the check digits on line 2 of a TD3 (passport) MRZ, keyed like the API's `checks`. */
export const MRZ_CHECK_DIGITS: Record<string, { index: number; label: string }> = {
  passport_number: { index: 9, label: 'Passport number' },
  date_of_birth: { index: 19, label: 'Date of birth' },
  expiry_date: { index: 27, label: 'Expiry date' },
  personal_number: { index: 42, label: 'Personal number' },
  composite: { index: 43, label: 'Whole line' },
}

/**
 * The two machine-readable lines as printed, with each check digit marked as passed or failed.
 * Filler characters are dimmed so the data stands out.
 */
export function MrzStrip({ lines, checks }: { lines: string[]; checks: Record<string, boolean> }) {
  const marks = new Map<number, { label: string; ok: boolean }>()
  for (const [name, ok] of Object.entries(checks)) {
    const digit = MRZ_CHECK_DIGITS[name]
    if (digit) marks.set(digit.index, { label: digit.label, ok })
  }
  return (
    <figure className="mrz" aria-label="Machine readable zone">
      {lines.map((line, row) => (
        <div key={row} className="mrz-line mono" aria-label={line}>
          {[...line].map((char, index) => {
            const mark = row === 1 ? marks.get(index) : undefined
            const className = mark ? (mark.ok ? 'mrz-check is-ok' : 'mrz-check is-bad') : char === '<' ? 'mrz-fill' : undefined
            return (
              <span
                key={index}
                className={className}
                title={mark ? `${mark.label} check digit ${mark.ok ? 'valid' : 'failed'}` : undefined}
                aria-hidden="true"
              >
                {char}
              </span>
            )
          })}
        </div>
      ))}
      {Object.keys(checks).length > 0 && (
        <figcaption className="mrz-legend">
          {Object.entries(checks).map(([name, ok]) => (
            <span key={name} className={ok ? 'mrz-chip is-ok' : 'mrz-chip is-bad'}>
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d={ok ? 'M20 6 9 17l-5-5' : 'M18 6 6 18M6 6l12 12'} />
              </svg>
              {MRZ_CHECK_DIGITS[name]?.label ?? name}
            </span>
          ))}
        </figcaption>
      )}
    </figure>
  )
}
