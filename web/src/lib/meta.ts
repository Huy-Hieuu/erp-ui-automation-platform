import type { ApplicationStatus, JobStatus, Recommendation, RuleCategory, Severity } from '../api'

export type Tone = 'neutral' | 'brand' | 'info' | 'ok' | 'warn' | 'fail'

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
  queued_for_erp: { label: 'Queued for ERP', tone: 'info' },
  erp_entering: { label: 'Robot entering', tone: 'info', live: true },
  in_review: { label: 'In review', tone: 'brand' },
  decision_queued: { label: 'Writing decision', tone: 'info', live: true },
  approved: { label: 'Approved', tone: 'ok' },
  rejected: { label: 'Rejected', tone: 'fail' },
  erp_failed: { label: 'ERP failed', tone: 'warn' },
}

/** Statuses where a robot is still working, so detail pages keep polling. */
export const ROBOT_ACTIVE_STATUSES: Partial<Record<ApplicationStatus, true>> = {
  queued_for_erp: true,
  erp_entering: true,
  decision_queued: true,
}

export const JOB_STATUS_META: Record<JobStatus, ToneMeta> = {
  queued: { label: 'Queued', tone: 'info' },
  running: { label: 'Running', tone: 'info', live: true },
  succeeded: { label: 'Succeeded', tone: 'ok' },
  failed: { label: 'Failed', tone: 'warn' },
  dead: { label: 'Dead', tone: 'fail' },
}

export const RECOMMENDATION_META: Record<Recommendation, ToneMeta> = {
  approve: { label: 'Approve', tone: 'ok' },
  reject: { label: 'Reject', tone: 'fail' },
  request_info: { label: 'Request info', tone: 'warn' },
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

/** Short, registrar-facing names for rule codes (dashboard summaries). */
export const RULE_LABEL: Record<string, string> = {
  'activity.count': 'Too many activities',
  'activity.external_approval': 'Activity needs external approval',
  'activity.incompatible': 'Incompatible activities',
  'activity.unknown': 'Unknown activity code',
  'capital.minimum': 'Capital below minimum',
  'document.expired': 'Passport expired',
  'document.expiring': 'Passport expiring soon',
  'document.low_confidence': 'Low OCR confidence',
  'document.mismatch': 'Form differs from passport',
  'document.missing': 'No passport uploaded',
  'document.mrz_check_failed': 'MRZ check digit failed',
  'document.mrz_unreadable': 'MRZ unreadable',
  'name.arabic_mismatch': 'Arabic name does not match',
  'name.arabic_missing': 'Arabic name missing',
  'name.arabic_script': 'Arabic name not in Arabic script',
  'name.characters': 'Invalid characters in name',
  'name.forbidden_word': 'Prohibited word in name',
  'name.legal_suffix': 'Wrong legal suffix',
  'name.length': 'Name length',
  'name.not_distinctive': 'Name not distinctive',
  'name.reserved_word': 'Reserved word in name',
  'name.similar': 'Similar to a registered name',
  'shareholder.count': 'Shareholder count',
  'shareholder.duplicate': 'Duplicate shareholder',
  'shareholder.minor': 'Shareholder under 18',
  'shareholder.total_shares': 'Shares do not add up to 100%',
}
