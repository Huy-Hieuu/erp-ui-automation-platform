import { describe, expect, it } from 'vitest'
import type { LegalForm } from '../../api'
import {
  EMPTY_COMPANY,
  emptyShareholder,
  firstInvalidStep,
  shareholderFieldKey,
  validateStep,
  type ShareholderDraft,
  type WizardDraft,
} from './wizard'

const LEGAL_FORMS: LegalForm[] = [
  { code: 'LLC', name: 'Limited Liability Company', suffix: 'LLC', min_capital: 50000 },
  { code: 'SOLE', name: 'Sole Establishment', suffix: '', min_capital: 10000 },
]

function shareholder(share: string): ShareholderDraft {
  return {
    ...emptyShareholder(),
    values: {
      full_name: 'AMIRA NOUR HADDAD',
      nationality: 'UTO',
      passport_number: 'X1234567',
      date_of_birth: '1990-01-01',
      passport_expiry: '2031-01-01',
    },
    share_percent: share,
  }
}

function completeDraft(): WizardDraft {
  return {
    company: {
      ...EMPTY_COMPANY,
      name_en: 'Blue Harbor Logistics LLC',
      name_ar: 'بلو هاربر للخدمات اللوجستية ذ.م.م',
      legal_form: 'LLC',
      activities: ['5229'],
      capital: '150000',
      contact_email: 'founder@example.test',
    },
    shareholders: [shareholder('60'), shareholder('40')],
  }
}

function withCompany(changes: Partial<WizardDraft['company']>): WizardDraft {
  const draft = completeDraft()
  return { ...draft, company: { ...draft.company, ...changes } }
}

describe('validateStep', () => {
  it('passes a complete application on every step', () => {
    const draft = completeDraft()
    for (const step of ['company', 'business', 'shareholders', 'review'] as const) {
      expect(validateStep(step, draft, LEGAL_FORMS)).toEqual({})
    }
    expect(firstInvalidStep(draft, LEGAL_FORMS)).toBeNull()
  })

  it('blocks an empty company name', () => {
    const errors = validateStep('company', withCompany({ name_en: '   ', name_ar: '' }), LEGAL_FORMS)
    expect(Object.keys(errors).sort()).toEqual(['name_ar', 'name_en'])
  })

  it('does not require the legal suffix client-side', () => {
    expect(validateStep('company', withCompany({ name_en: 'Blue Harbor Logistics' }), LEGAL_FORMS)).toEqual({})
  })

  it('requires a known legal form', () => {
    expect(validateStep('company', withCompany({ legal_form: '' }), LEGAL_FORMS)).toHaveProperty('legal_form')
  })

  it('requires a positive capital at or above the legal form minimum', () => {
    expect(validateStep('business', withCompany({ capital: '' }), LEGAL_FORMS).capital).toBe('Enter the share capital.')
    expect(validateStep('business', withCompany({ capital: '0' }), LEGAL_FORMS).capital).toBe('Enter the share capital.')
    expect(validateStep('business', withCompany({ capital: '20000' }), LEGAL_FORMS).capital).toMatch(/at least 50,000/)
    expect(validateStep('business', withCompany({ capital: '20000', legal_form: 'SOLE' }), LEGAL_FORMS)).toEqual({})
  })

  it('requires at least one activity', () => {
    expect(validateStep('business', withCompany({ activities: [] }), LEGAL_FORMS)).toHaveProperty('activities')
  })

  it('rejects an invalid contact email', () => {
    for (const email of ['', 'founder', 'founder@example', 'a b@example.test']) {
      expect(validateStep('business', withCompany({ contact_email: email }), LEGAL_FORMS)).toHaveProperty('contact_email')
    }
  })

  it('requires at least one shareholder', () => {
    const errors = validateStep('shareholders', { ...completeDraft(), shareholders: [] }, LEGAL_FORMS)
    expect(errors).toHaveProperty('shareholders')
  })

  it('requires shares to total 100', () => {
    const under = validateStep('shareholders', { ...completeDraft(), shareholders: [shareholder('60'), shareholder('30')] }, LEGAL_FORMS)
    expect(under.shares_total).toMatch(/currently 90%/)
    const over = validateStep('shareholders', { ...completeDraft(), shareholders: [shareholder('60'), shareholder('50')] }, LEGAL_FORMS)
    expect(over).toHaveProperty('shares_total')
    const thirds = [shareholder('33.33'), shareholder('33.33'), shareholder('33.34')]
    expect(validateStep('shareholders', { ...completeDraft(), shareholders: thirds }, LEGAL_FORMS)).toEqual({})
  })

  it('flags missing passport details per shareholder field', () => {
    const incomplete = { ...shareholder('100'), values: { ...shareholder('100').values, passport_number: ' ' } }
    const errors = validateStep('shareholders', { ...completeDraft(), shareholders: [incomplete] }, LEGAL_FORMS)
    expect(Object.keys(errors)).toEqual([shareholderFieldKey(incomplete.key, 'passport_number')])
  })

  it('points review back to the first step with a problem', () => {
    const draft = { ...withCompany({ contact_email: 'nope' }), shareholders: [shareholder('10')] }
    expect(validateStep('review', draft, LEGAL_FORMS)).toHaveProperty('contact_email')
    expect(firstInvalidStep(draft, LEGAL_FORMS)).toBe(1)
  })
})
