import { formatPercent } from '../lib/format'
import './ConfidenceBar.css'

export type ConfidenceLevel = 'high' | 'medium' | 'low'

/** Review thresholds: >= 0.90 trusted, >= 0.75 worth a glance, below needs checking. */
export function confidenceLevel(value: number): ConfidenceLevel {
  if (value >= 0.9) return 'high'
  if (value >= 0.75) return 'medium'
  return 'low'
}

interface ConfidenceBarProps {
  value: number
  label?: string
  compact?: boolean
}

export function ConfidenceBar({ value, label = 'Confidence', compact = false }: ConfidenceBarProps) {
  const clamped = Math.min(1, Math.max(0, value))
  const level = confidenceLevel(clamped)
  const percent = formatPercent(clamped)
  return (
    <div className={compact ? 'confidence is-compact' : 'confidence'} data-level={level} title={`${label}: ${percent}`}>
      <div
        className="confidence-track"
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(clamped * 100)}
        aria-valuetext={`${percent} (${level})`}
      >
        <div className="confidence-fill" style={{ width: percent }} />
      </div>
      <span className="confidence-value">{percent}</span>
    </div>
  )
}
