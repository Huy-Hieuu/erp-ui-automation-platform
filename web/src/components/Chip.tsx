import type { ReactNode } from 'react'
import type { ApplicationStatus, JobStatus, Recommendation } from '../api'
import { JOB_STATUS_META, RECOMMENDATION_META, STATUS_META, type Tone } from '../lib/meta'
import { Icon } from './Icon'
import './Chip.css'

interface ChipProps {
  tone?: Tone
  dot?: boolean
  live?: boolean
  size?: 'sm' | 'md'
  title?: string
  children: ReactNode
}

export function Chip({ tone = 'neutral', dot = false, live = false, size = 'md', title, children }: ChipProps) {
  return (
    <span className={`chip chip-${tone} chip-${size}`} title={title}>
      {dot && <span className={live ? 'chip-dot is-live' : 'chip-dot'} aria-hidden="true" />}
      {children}
    </span>
  )
}

export function StatusChip({ status }: { status: ApplicationStatus }) {
  const meta = STATUS_META[status] ?? { label: status, tone: 'neutral' as const }
  return (
    <Chip tone={meta.tone} dot live={meta.live}>
      {meta.label}
    </Chip>
  )
}

export function JobStatusChip({ status }: { status: JobStatus }) {
  const meta = JOB_STATUS_META[status] ?? { label: status, tone: 'neutral' as const }
  return (
    <Chip tone={meta.tone} dot live={meta.live} size="sm">
      {meta.label}
    </Chip>
  )
}

export function RecommendationChip({ recommendation }: { recommendation: Recommendation }) {
  const meta = RECOMMENDATION_META[recommendation]
  return (
    <Chip tone={meta.tone} size="sm" title="AI recommendation (advisory)">
      <Icon name="sparkle" size={11} strokeWidth={0} fill="currentColor" />
      {meta.label}
    </Chip>
  )
}
