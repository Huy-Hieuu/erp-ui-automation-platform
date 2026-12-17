import type { ApplicationStatus, JobStatus, Recommendation, RuleCategory, Severity } from '../api'

export type Tone = 'neutral' | 'accent' | 'blue' | 'violet' | 'green' | 'amber' | 'orange' | 'red'

interface ToneMeta {
  label: string
  tone: Tone
  live?: boolean
}

/** Lifecycle order; also the order of the filter tabs on the review queue. */
export const STATUS_ORDER: ApplicationStatus[] = [
  'in_review',
  'submitted',
  'queued_for_erp',
  'erp_entering',
  'decision_queued',
  'erp_failed',
  'approved',
  'rejected',
]

export const STATUS_META: Record<ApplicationStatus, ToneMeta> = {
  submitted: { label: 'Submitted', tone: 'neutral' },
  queued_for_erp: { label: 'Queued for ERP', tone: 'blue' },
  erp_entering: { label: 'Robot entering', tone: 'violet', live: true },
  in_review: { label: 'In review', tone: 'accent' },
  decision_queued: { label: 'Decision queued', tone: 'violet', live: true },
  approved: { label: 'Approved', tone: 'green' },
  rejected: { label: 'Rejected', tone: 'red' },
  erp_failed: { label: 'ERP failed', tone: 'orange' },
}

/** Statuses where a robot is still working, so detail pages keep polling. */
export const ROBOT_ACTIVE_STATUSES: Partial<Record<ApplicationStatus, true>> = {
  queued_for_erp: true,
  erp_entering: true,
  decision_queued: true,
}

export const JOB_STATUS_META: Record<JobStatus, ToneMeta> = {
  queued: { label: 'Queued', tone: 'blue' },
  running: { label: 'Running', tone: 'violet', live: true },
  succeeded: { label: 'Succeeded', tone: 'green' },
  failed: { label: 'Failed', tone: 'orange' },
  dead: { label: 'Dead', tone: 'red' },
}

export const RECOMMENDATION_META: Record<Recommendation, ToneMeta> = {
  approve: { label: 'Approve', tone: 'green' },
  reject: { label: 'Reject', tone: 'red' },
  request_info: { label: 'Request info', tone: 'amber' },
}

export const SEVERITY_META: Record<Severity, { label: string; rank: number }> = {
  fail: { label: 'Fail', rank: 0 },
  warn: { label: 'Warning', rank: 1 },
  pass: { label: 'Pass', rank: 2 },
}

export const CATEGORY_ORDER: RuleCategory[] = ['name', 'activity', 'shareholder', 'document', 'capital']

export const CATEGORY_LABEL: Record<RuleCategory, string> = {
  name: 'Company name',
  activity: 'Activities',
  shareholder: 'Shareholders',
  document: 'Documents',
  capital: 'Capital',
}

export const JOB_KIND_LABEL: Record<string, string> = {
  'erp.register_application': 'Register application',
  'erp.record_decision': 'Record decision',
}

export const FIELD_LABEL: Record<string, string> = {
  surname: 'Surname',
  given_names: 'Given names',
  passport_number: 'Passport no.',
  nationality: 'Nationality',
  date_of_birth: 'Date of birth',
  sex: 'Sex',
  expiry_date: 'Expiry date',
  issuing_country: 'Issuing state',
}

export const FIELD_ORDER = Object.keys(FIELD_LABEL)
