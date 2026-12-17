// Typed client for the FastAPI backend. Types mirror the shared HTTP contract.

export type ApplicationStatus =
  | 'submitted'
  | 'queued_for_erp'
  | 'erp_entering'
  | 'in_review'
  | 'decision_queued'
  | 'approved'
  | 'rejected'
  | 'erp_failed'

export type Severity = 'pass' | 'warn' | 'fail'
export type RuleCategory = 'name' | 'activity' | 'shareholder' | 'document' | 'capital'
export type Recommendation = 'approve' | 'reject' | 'request_info'
export type FieldSource = 'mrz' | 'viz' | 'azure'
export type OcrProvider = 'tesseract' | 'azure'
export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'dead'
export type JobKind = 'erp.register_application' | 'erp.record_decision'
/**
 * Robot step names: find_existing, create, create:check, read_back, correct, shareholder_N,
 * shareholder_N:check, set_status, set_status:check, verify, plus the recovery markers relogin and
 * retry. `:check` steps look for a write that may already have happened before repeating it.
 */
export type StepName = string
export type StepOutcome = 'ok' | 'retry' | 'error' | 'skipped'
export type DecisionKind = 'approve' | 'reject'

export interface RuleResult {
  code: string
  category: RuleCategory
  severity: Severity
  message: string
  field: string | null
}

// Catalog

export interface LegalForm {
  code: string
  name: string
  suffix: string
  min_capital: number
}

export interface Activity {
  code: string
  name: string
  group: string
  requires_approval: boolean
}

export interface Catalog {
  legal_forms: LegalForm[]
  activities: Activity[]
}

// Document AI

export interface FieldReading {
  name: string
  value: string | null
  confidence: number
  source: FieldSource
  check_digit_valid?: boolean | null
}

export interface MrzResult {
  format: 'TD3'
  lines: string[]
  valid: boolean
  checks: Record<string, boolean>
  fields: Record<string, string>
}

export interface PassportExtraction {
  provider: OcrProvider
  fields: Record<string, FieldReading>
  mrz: MrzResult | null
  overall_confidence: number
  warnings: string[]
}

export interface SuggestedShareholder {
  full_name: string | null
  nationality: string | null
  passport_number: string | null
  date_of_birth: string | null
  passport_expiry: string | null
}

export interface PassportUpload {
  document_id: string
  provider: OcrProvider
  extraction: PassportExtraction
  suggested: SuggestedShareholder
}

// Applications

export type RuleCounts = Record<Severity, number>

export interface ApplicationSummary {
  id: string
  reference: string
  company_name_en: string
  company_name_ar: string
  status: ApplicationStatus
  shareholder_count: number
  worst_severity: Severity | null
  rule_counts: RuleCounts
  min_confidence: number | null
  recommendation: Recommendation | null
  erp_number: string | null
  created_at: string
  updated_at: string
}

export interface ApplicationList {
  items: ApplicationSummary[]
  counts: Partial<Record<ApplicationStatus, number>>
}

export interface DocumentSummary {
  id: string
  provider: OcrProvider
  overall_confidence: number
  fields: FieldReading[]
  mrz: Pick<MrzResult, 'valid' | 'checks' | 'lines'> | null
  warnings: string[]
}

export interface Shareholder {
  id: string
  position: number
  full_name: string
  nationality: string
  passport_number: string
  date_of_birth: string
  passport_expiry: string
  share_percent: number
  document: DocumentSummary | null
}

export interface NameAssessment {
  english_name_ok: boolean
  arabic_name_consistent: boolean
  transliteration: string
  notes: string
}

export interface Risk {
  severity: 'low' | 'medium' | 'high'
  text: string
}

export interface DecisionSupport {
  provider: string
  model: string
  recommendation: Recommendation
  confidence: number
  summary: string
  name_assessment: NameAssessment
  risks: Risk[]
  questions_for_applicant: string[]
}

export interface ErpRecord {
  number: string | null
  entered_at: string | null
  verified: boolean
}

export interface Decision {
  decision: DecisionKind
  reason: string
  decided_by: string
  decided_at: string
}

export interface JobStep {
  step: StepName
  outcome: StepOutcome
  detail: string
  duration_ms: number
  worker: string
  at: string
}

export interface Job {
  id: number
  kind: JobKind
  status: JobStatus
  attempts: number
  last_error: string | null
  created_at: string
  finished_at: string | null
  steps: JobStep[]
}

export interface AuditEntry {
  id: number
  at: string
  actor: string
  action: string
  details: Record<string, unknown>
}

export interface ApplicationDetail {
  id: string
  reference: string
  status: ApplicationStatus
  company: {
    name_en: string
    name_ar: string
    legal_form: string
    activities: { code: string; name: string }[]
    capital: number
  }
  contact_email: string
  shareholders: Shareholder[]
  rule_results: RuleResult[]
  decision_support: DecisionSupport | null
  erp: ErpRecord | null
  decision: Decision | null
  last_error: string | null
  jobs: Job[]
  audit: AuditEntry[]
  created_at: string
  updated_at: string
}

export interface NewShareholder {
  full_name: string
  nationality: string
  passport_number: string
  date_of_birth: string
  passport_expiry: string
  share_percent: number
  document_id: string | null
}

export interface NewApplication {
  company_name_en: string
  company_name_ar: string
  legal_form: string
  activities: string[]
  capital: number
  contact_email: string
  shareholders: NewShareholder[]
}

export interface CreatedApplication {
  id: string
  reference: string
  status: ApplicationStatus
}

export interface NameCheckRequest {
  name_en: string
  name_ar: string
  legal_form: string
}

export interface DecisionRequest {
  decision: DecisionKind
  reason: string
  reviewer: string
}

// Jobs

export interface JobListItem {
  id: number
  kind: JobKind
  status: JobStatus
  attempts: number
  application_id: string
  reference: string
  last_error: string | null
  locked_by: string | null
  created_at: string
  finished_at: string | null
}

export interface JobList {
  items: JobListItem[]
  stats: Record<JobStatus, number>
}

// Overview

export interface DailyPoint {
  day: string
  submitted: number
  entered: number
  approved: number
  rejected: number
  jobs_clean: number
  jobs_recovered: number
  jobs_failed: number
}

export interface OverviewKpis {
  submitted: number
  awaiting_decision: number
  approved: number
  rejected: number
  median_entry_seconds: number | null
  jobs_succeeded: number
  jobs_failed: number
  relogins: number
  retries: number
  resumed: number
  read_backs: number
}

export interface ActivityItem {
  id: number
  at: string
  actor: string
  action: string
  details: Record<string, unknown>
  application_id: string | null
  reference: string | null
  company_name_en: string | null
}

export interface Overview {
  days: number
  daily: DailyPoint[]
  kpis: OverviewKpis
  status_counts: Partial<Record<ApplicationStatus, number>>
  rules: Partial<Record<RuleCategory, RuleCounts>>
  top_issues: { code: string; category: RuleCategory; severity: Severity; n: number }[]
  /** Field confidence counts: bin 0 is below 0.50, bins 1-10 are 0.05 wide up to 1.00. */
  ocr: { bins: number[]; documents: number; mean_confidence: number | null; mrz_valid: number }
  activity: ActivityItem[]
}

// Robots

export interface RobotStep {
  job_id: number
  attempt: number
  step: StepName
  outcome: StepOutcome
  detail: string
  duration_ms: number
  worker: string
  at: string
}

export interface RobotJobRef {
  id: number
  kind: JobKind
  status: JobStatus
  attempts: number
  application_id: string
  reference: string
  company_name_en: string
  created_at: string
  finished_at: string | null
}

export interface RobotWorker {
  name: string
  online: boolean
  busy: boolean
  heartbeat_at: string | null
  frame_at: string | null
  frame_step: string | null
  job: RobotJobRef | null
  steps: RobotStep[]
  stats: { jobs: number; steps: number; recoveries: number; relogins: number; last_step_at: string | null }
}

export interface TimelineStep {
  id: number
  worker: string
  job_id: number
  attempt: number
  step: StepName
  outcome: StepOutcome
  duration_ms: number
  /** When the step finished; it started `duration_ms` earlier. */
  at: string
}

export interface RobotPool {
  workers: RobotWorker[]
  timeline: {
    end: string | null
    minutes: number
    steps: TimelineStep[]
    jobs: Record<string, { reference: string; kind: JobKind; status: JobStatus; application_id: string }>
  }
  stats: Record<JobStatus, number>
}

export interface PassportSample {
  file: string
  name: string
  scenario: string
  nationality: string
}

// Transport

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

interface ValidationIssue {
  loc?: (string | number)[]
  msg?: string
}

function describeError(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    return (detail as ValidationIssue[])
      .map((issue) => {
        const where = issue.loc?.filter((part) => part !== 'body').join('.')
        return where ? `${where}: ${issue.msg ?? 'invalid'}` : (issue.msg ?? 'invalid')
      })
      .join('; ')
  }
  return `Request failed with status ${status}`
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  if (typeof init.body === 'string') headers.set('Content-Type', 'application/json')

  const response = await fetch(`/api${path}`, { ...init, headers })
  const text = await response.text()
  let body: unknown = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = null
    }
  }
  if (!response.ok) throw new ApiError(response.status, describeError(response.status, body))
  return body as T
}

export const api = {
  catalog: (signal?: AbortSignal) => request<Catalog>('/catalog', { signal }),

  uploadPassport: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<PassportUpload>('/documents/passport', { method: 'POST', body: form })
  },

  documentImageUrl: (documentId: string) => `/api/documents/${encodeURIComponent(documentId)}/image`,

  checkName: (body: NameCheckRequest, signal?: AbortSignal) =>
    request<{ results: RuleResult[] }>('/name-check', { method: 'POST', body: JSON.stringify(body), signal }),

  /** The same idempotency key returns the same application, so double submits and retries are safe. */
  createApplication: (body: NewApplication, idempotencyKey: string) =>
    request<CreatedApplication>('/applications', {
      method: 'POST',
      body: JSON.stringify(body),
      headers: { 'Idempotency-Key': idempotencyKey },
    }),

  listApplications: (filter: { status?: string; q?: string }, signal?: AbortSignal) => {
    const params = new URLSearchParams()
    if (filter.status) params.set('status', filter.status)
    if (filter.q) params.set('q', filter.q)
    const query = params.size > 0 ? `?${params.toString()}` : ''
    return request<ApplicationList>(`/applications${query}`, { signal })
  },

  getApplication: (id: string, signal?: AbortSignal) =>
    request<ApplicationDetail>(`/applications/${encodeURIComponent(id)}`, { signal }),

  decide: (id: string, body: DecisionRequest) =>
    request<{ status: ApplicationStatus; job_id: number }>(`/applications/${encodeURIComponent(id)}/decision`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  listJobs: (limit: number, signal?: AbortSignal) => request<JobList>(`/jobs?limit=${limit}`, { signal }),

  overview: (days: number, signal?: AbortSignal) => request<Overview>(`/overview?days=${days}`, { signal }),

  robots: (signal?: AbortSignal) => request<RobotPool>('/robots', { signal }),

  /** `version` busts the browser cache whenever the worker publishes a new frame. */
  robotFrameUrl: (worker: string, version: string) =>
    `/api/robots/${encodeURIComponent(worker)}/frame?v=${encodeURIComponent(version)}`,

  passportSamples: (signal?: AbortSignal) => request<PassportSample[]>('/documents/samples', { signal }),

  passportSampleUrl: (file: string) => `/api/documents/samples/${encodeURIComponent(file)}`,

  retryJob: (id: number) => request<{ status: JobStatus }>(`/jobs/${id}/retry`, { method: 'POST' }),
}
