import type { LegalForm, OcrProvider, PassportExtraction, PassportUpload } from '../../api'
import { formatNumber } from '../../lib/format'

export interface CompanyDraft {
  name_en: string
  name_ar: string
  legal_form: string
  activities: string[]
  /** Digits only; the input shows it with thousands separators. */
  capital: string
  contact_email: string
}

export type DraftField = 'full_name' | 'nationality' | 'passport_number' | 'date_of_birth' | 'passport_expiry'

export interface ShareholderDraft {
  key: string
  values: Record<DraftField, string>
  share_percent: string
  document_id: string | null
  provider: OcrProvider | null
  overall_confidence: number | null
  confidence: Partial<Record<DraftField, number>>
  edited: Partial<Record<DraftField, true>>
  warnings: string[]
  extraction: PassportExtraction | null
}

export interface WizardDraft {
  company: CompanyDraft
  shareholders: ShareholderDraft[]
}

export const STEPS = [
  { id: 'company', title: 'Company name' },
  { id: 'business', title: 'Business details' },
  { id: 'shareholders', title: 'Shareholders' },
  { id: 'review', title: 'Review and submit' },
] as const

export type StepId = (typeof STEPS)[number]['id']

/** Field key -> message. Shareholder fields use `shareholder.<key>.<field>`. Empty when the step is complete. */
export type StepErrors = Record<string, string>

export const EMPTY_COMPANY: CompanyDraft = {
  name_en: '',
  name_ar: '',
  legal_form: '',
  activities: [],
  capital: '',
  contact_email: '',
}

export function emptyShareholder(): ShareholderDraft {
  return {
    key: crypto.randomUUID(),
    values: { full_name: '', nationality: '', passport_number: '', date_of_birth: '', passport_expiry: '' },
    share_percent: '',
    document_id: null,
    provider: null,
    overall_confidence: null,
    confidence: {},
    edited: {},
    warnings: [],
    extraction: null,
  }
}

/** Applies a passport upload: suggested values fill the form, per-field confidence comes from the extraction. */
export function applyUpload(draft: ShareholderDraft, upload: PassportUpload): ShareholderDraft {
  const fields = upload.extraction.fields
  const confidenceOf = (name: string) => fields[name]?.confidence
  const nameParts = [confidenceOf('surname'), confidenceOf('given_names')].filter((value) => value !== undefined)

  const confidence: Partial<Record<DraftField, number>> = {
    full_name: nameParts.length > 0 ? Math.min(...nameParts) : undefined,
    nationality: confidenceOf('nationality'),
    passport_number: confidenceOf('passport_number'),
    date_of_birth: confidenceOf('date_of_birth'),
    passport_expiry: confidenceOf('expiry_date'),
  }
  const values = { ...draft.values }
  for (const field of Object.keys(values) as DraftField[]) {
    const suggested = upload.suggested[field]
    if (suggested) values[field] = suggested
  }
  return {
    ...draft,
    values,
    document_id: upload.document_id,
    provider: upload.provider,
    overall_confidence: upload.extraction.overall_confidence,
    confidence,
    edited: {},
    warnings: upload.extraction.warnings,
    extraction: upload.extraction,
  }
}

export function round(value: number): number {
  return Math.round(value * 100) / 100
}

export function totalShare(shareholders: ShareholderDraft[]): number {
  return round(shareholders.reduce((sum, shareholder) => sum + (Number(shareholder.share_percent) || 0), 0))
}

export function sharesComplete(shareholders: ShareholderDraft[]): boolean {
  return Math.abs(totalShare(shareholders) - 100) < 0.001
}

export function shareholderFieldKey(key: string, field: DraftField | 'share_percent'): string {
  return `shareholder.${key}.${field}`
}

const EMAIL = /^\S+@\S+\.\S+$/

const SHAREHOLDER_MESSAGES: Record<DraftField, string> = {
  full_name: 'Enter the full name.',
  nationality: 'Enter the nationality code.',
  passport_number: 'Enter the passport number.',
  date_of_birth: 'Enter the date of birth.',
  passport_expiry: 'Enter the passport expiry date.',
}

/** The checks that block Continue on one step. Review re-runs every earlier step. */
export function validateStep(step: StepId, draft: WizardDraft, legalForms: LegalForm[]): StepErrors {
  const { company, shareholders } = draft
  const errors: StepErrors = {}
  const legalForm = legalForms.find((form) => form.code === company.legal_form)

  if (step === 'company') {
    if (!company.name_en.trim()) errors.name_en = 'Enter the company name in English.'
    if (!company.name_ar.trim()) errors.name_ar = 'Enter the company name in Arabic.'
    if (!legalForm) errors.legal_form = 'Choose a legal form.'
  }

  if (step === 'business') {
    if (company.activities.length === 0) errors.activities = 'Select at least one business activity.'
    const capital = Number(company.capital)
    if (!(capital > 0)) errors.capital = 'Enter the share capital.'
    else if (legalForm && capital < legalForm.min_capital) {
      errors.capital = `Share capital for ${legalForm.name} must be at least ${formatNumber(legalForm.min_capital)}.`
    }
    if (!EMAIL.test(company.contact_email.trim())) errors.contact_email = 'Enter a valid contact email.'
  }

  if (step === 'shareholders') {
    if (shareholders.length === 0) errors.shareholders = 'Add at least one shareholder.'
    for (const shareholder of shareholders) {
      for (const field of Object.keys(SHAREHOLDER_MESSAGES) as DraftField[]) {
        if (!shareholder.values[field].trim()) {
          errors[shareholderFieldKey(shareholder.key, field)] = SHAREHOLDER_MESSAGES[field]
        }
      }
      if (!(Number(shareholder.share_percent) > 0)) {
        errors[shareholderFieldKey(shareholder.key, 'share_percent')] = 'Enter the share.'
      }
    }
    if (shareholders.length > 0 && !sharesComplete(shareholders)) {
      errors.shares_total = `Shares must add up to 100% (currently ${totalShare(shareholders)}%).`
    }
  }

  if (step === 'review') {
    for (const earlier of STEPS) {
      if (earlier.id !== 'review') Object.assign(errors, validateStep(earlier.id, draft, legalForms))
    }
  }

  return errors
}

/** The first step with a blocking problem, or null when everything is ready to submit. */
export function firstInvalidStep(draft: WizardDraft, legalForms: LegalForm[]): number | null {
  const index = STEPS.findIndex(
    (step) => step.id !== 'review' && Object.keys(validateStep(step.id, draft, legalForms)).length > 0,
  )
  return index === -1 ? null : index
}
