import { useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { api, type Activity, type CreatedApplication, type LegalForm, type NewApplication } from '../../api'
import { Icon } from '../../components/Icon'
import { ErrorBanner, LoadingBlock } from '../../components/States'
import { formatNumber } from '../../lib/format'
import { usePolling } from '../../lib/hooks'
import { NameCheck } from './NameCheck'
import { emptyShareholder, ShareholderEditor, type ShareholderDraft } from './ShareholderEditor'
import './portal.css'

interface CompanyDraft {
  name_en: string
  name_ar: string
  legal_form: string
  activities: string[]
  capital: string
  contact_email: string
}

const EMPTY_COMPANY: CompanyDraft = {
  name_en: '',
  name_ar: '',
  legal_form: '',
  activities: [],
  capital: '',
  contact_email: '',
}

function groupActivities(activities: Activity[]): [string, Activity[]][] {
  const groups = new Map<string, Activity[]>()
  for (const activity of activities) {
    const group = groups.get(activity.group)
    if (group) group.push(activity)
    else groups.set(activity.group, [activity])
  }
  return [...groups.entries()]
}

/** Human readable problems that block submission; empty when the form is complete. */
function findProblems(company: CompanyDraft, legalForm: LegalForm | undefined, shareholders: ShareholderDraft[]): string[] {
  const problems: string[] = []
  if (!company.name_en.trim()) problems.push('Enter the company name in English.')
  if (!company.name_ar.trim()) problems.push('Enter the company name in Arabic.')
  if (!legalForm) problems.push('Choose a legal form.')
  if (company.activities.length === 0) problems.push('Select at least one business activity.')
  const capital = Number(company.capital)
  if (!(capital > 0)) problems.push('Enter the share capital.')
  else if (legalForm && capital < legalForm.min_capital) {
    problems.push(`Share capital for ${legalForm.name} must be at least ${formatNumber(legalForm.min_capital)}.`)
  }
  if (!/^\S+@\S+\.\S+$/.test(company.contact_email.trim())) problems.push('Enter a valid contact email.')
  shareholders.forEach((shareholder, index) => {
    const missing = Object.values(shareholder.values).some((value) => !value.trim())
    if (missing) problems.push(`Complete all passport details for shareholder ${index + 1}.`)
    if (!(Number(shareholder.share_percent) > 0)) problems.push(`Enter the share for shareholder ${index + 1}.`)
  })
  const total = shareholders.reduce((sum, shareholder) => sum + (Number(shareholder.share_percent) || 0), 0)
  if (Math.abs(total - 100) > 0.001) problems.push(`Shares must add up to 100% (currently ${round(total)}%).`)
  return problems
}

function round(value: number): number {
  return Math.round(value * 100) / 100
}

export function PortalPage() {
  const catalog = usePolling('catalog', (signal) => api.catalog(signal), null)
  const [company, setCompany] = useState<CompanyDraft>(EMPTY_COMPANY)
  const [shareholders, setShareholders] = useState<ShareholderDraft[]>(() => [emptyShareholder()])
  const [attempted, setAttempted] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [created, setCreated] = useState<CreatedApplication | null>(null)
  // One key per form session: a double click or a retry returns the same application.
  const [idempotencyKey, setIdempotencyKey] = useState(() => crypto.randomUUID())

  const legalForms = catalog.data?.legal_forms ?? []
  const legalForm = company.legal_form || legalForms[0]?.code || ''
  const selectedForm = legalForms.find((form) => form.code === legalForm)
  const suffix = selectedForm?.suffix
  const totalShare = shareholders.reduce((sum, shareholder) => sum + (Number(shareholder.share_percent) || 0), 0)
  const problems = findProblems(company, selectedForm, shareholders)

  const updateCompany = <K extends keyof CompanyDraft>(key: K, value: CompanyDraft[K]) =>
    setCompany((current) => ({ ...current, [key]: value }))

  const toggleActivity = (code: string) =>
    setCompany((current) => ({
      ...current,
      activities: current.activities.includes(code)
        ? current.activities.filter((value) => value !== code)
        : [...current.activities, code],
    }))

  const updateShareholder = (key: string, update: (draft: ShareholderDraft) => ShareholderDraft) =>
    setShareholders((current) => current.map((draft) => (draft.key === key ? update(draft) : draft)))

  const reset = () => {
    setCompany(EMPTY_COMPANY)
    setShareholders([emptyShareholder()])
    setAttempted(false)
    setSubmitError(null)
    setCreated(null)
    setIdempotencyKey(crypto.randomUUID())
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setAttempted(true)
    if (problems.length > 0) return
    const body: NewApplication = {
      company_name_en: company.name_en.trim(),
      company_name_ar: company.name_ar.trim(),
      legal_form: legalForm,
      activities: company.activities,
      capital: Number(company.capital),
      contact_email: company.contact_email.trim(),
      shareholders: shareholders.map((shareholder) => ({
        full_name: shareholder.values.full_name.trim(),
        nationality: shareholder.values.nationality.trim(),
        passport_number: shareholder.values.passport_number.trim(),
        date_of_birth: shareholder.values.date_of_birth,
        passport_expiry: shareholder.values.passport_expiry,
        share_percent: Number(shareholder.share_percent),
        document_id: shareholder.document_id,
      })),
    }
    setSubmitting(true)
    setSubmitError(null)
    try {
      setCreated(await api.createApplication(body, idempotencyKey))
      window.scrollTo(0, 0)
    } catch (cause) {
      setSubmitError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setSubmitting(false)
    }
  }

  if (created) {
    return (
      <div className="portal">
        <div className="portal-inner">
          <div className="portal-success">
            <span className="portal-success-icon">
              <Icon name="check" size={28} strokeWidth={2.4} />
            </span>
            <h1>Application submitted</h1>
            <p className="portal-lead">Keep this reference for any questions about your registration.</p>
            <p className="portal-reference mono">{created.reference}</p>
            <p className="portal-success-text">
              We are entering your application into the registry system now. A registrar reviews it next and you will
              hear back at the contact email you provided.
            </p>
            <div className="portal-success-actions">
              <button type="button" className="btn btn-lg" onClick={reset}>
                Register another company
              </button>
              <Link to={`/applications/${created.id}`} className="btn btn-lg btn-primary">
                Open in review workspace
                <Icon name="arrowRight" size={15} />
              </Link>
            </div>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="portal">
      <div className="portal-hero">
        <div className="portal-inner">
          <span className="portal-kicker">Utopia Business Registry</span>
          <h1>Register your company</h1>
          <p className="portal-lead">
            Four short steps. Upload each shareholder&apos;s passport and we fill in their details for you.
          </p>
        </div>
      </div>

      <div className="portal-inner">
        {catalog.error && <ErrorBanner error={catalog.error} onRetry={catalog.reload} />}
        {catalog.loading && <LoadingBlock label="Loading registry catalog" />}

        {catalog.data && (
          <form className="portal-form" onSubmit={(event) => void submit(event)} noValidate>
            <PortalSection step={1} title="Company name" hint="Your name in English and Arabic, as it should appear on the register.">
              <div className="portal-grid">
                <div className="field">
                  <label className="field-label" htmlFor="name-en">
                    Name in English
                  </label>
                  <input
                    id="name-en"
                    className="input"
                    placeholder={`Blue Harbor Logistics ${suffix ?? 'LLC'}`}
                    value={company.name_en}
                    onChange={(event) => updateCompany('name_en', event.target.value)}
                  />
                  {suffix && <span className="field-hint">Should end with &quot;{suffix}&quot;.</span>}
                </div>
                <div className="field">
                  <label className="field-label" htmlFor="name-ar">
                    Name in Arabic
                  </label>
                  <input
                    id="name-ar"
                    className="input arabic portal-ar"
                    dir="rtl"
                    lang="ar"
                    placeholder="بلو هاربر للخدمات اللوجستية ذ.م.م"
                    value={company.name_ar}
                    onChange={(event) => updateCompany('name_ar', event.target.value)}
                  />
                </div>
              </div>
              {company.name_en.trim() && (
                <NameCheck
                  request={{ name_en: company.name_en.trim(), name_ar: company.name_ar.trim(), legal_form: legalForm }}
                />
              )}
            </PortalSection>

            <PortalSection step={2} title="Business details" hint="Legal form, what the company will do, and its capital.">
              <div className="portal-grid">
                <div className="field">
                  <label className="field-label" htmlFor="legal-form">
                    Legal form
                  </label>
                  <select
                    id="legal-form"
                    className="select"
                    value={legalForm}
                    onChange={(event) => updateCompany('legal_form', event.target.value)}
                  >
                    {legalForms.map((form) => (
                      <option key={form.code} value={form.code}>
                        {form.name} ({form.suffix})
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label" htmlFor="capital">
                    Share capital
                  </label>
                  <input
                    id="capital"
                    className="input"
                    type="number"
                    min={0}
                    step={1000}
                    inputMode="numeric"
                    placeholder="150000"
                    value={company.capital}
                    onChange={(event) => updateCompany('capital', event.target.value)}
                  />
                  {selectedForm && (
                    <span className="field-hint">Minimum {formatNumber(selectedForm.min_capital)} for this legal form.</span>
                  )}
                </div>
              </div>
              <fieldset className="activities">
                <legend className="field-label">
                  Business activities <span className="muted">({company.activities.length} selected)</span>
                </legend>
                {groupActivities(catalog.data.activities).map(([group, activities]) => (
                  <div key={group} className="activity-group">
                    <span className="activity-group-name">{group}</span>
                    <div className="activity-options">
                      {activities.map((activity) => {
                        const selected = company.activities.includes(activity.code)
                        return (
                          <button
                            key={activity.code}
                            type="button"
                            className={selected ? 'activity-option is-selected' : 'activity-option'}
                            aria-pressed={selected}
                            onClick={() => toggleActivity(activity.code)}
                          >
                            <span className="activity-check" aria-hidden="true">
                              {selected && <Icon name="check" size={11} strokeWidth={3} />}
                            </span>
                            {activity.name}
                            {activity.requires_approval && (
                              <span className="activity-flag" title="Needs approval from a sector authority">
                                approval
                              </span>
                            )}
                          </button>
                        )
                      })}
                    </div>
                  </div>
                ))}
              </fieldset>
            </PortalSection>

            <PortalSection
              step={3}
              title="Shareholders"
              hint="Everyone who owns shares. Fields filled from a passport stay editable."
              aside={
                <span className={Math.abs(totalShare - 100) < 0.001 ? 'share-total is-ok' : 'share-total'}>
                  {round(totalShare)}% of 100%
                </span>
              }
            >
              <div className="sh-list">
                {shareholders.map((draft, index) => (
                  <ShareholderEditor
                    key={draft.key}
                    index={index}
                    draft={draft}
                    canRemove={shareholders.length > 1}
                    onChange={(update) => updateShareholder(draft.key, update)}
                    onRemove={() => setShareholders((current) => current.filter((item) => item.key !== draft.key))}
                  />
                ))}
              </div>
              <button
                type="button"
                className="btn add-shareholder"
                onClick={() => setShareholders((current) => [...current, emptyShareholder()])}
              >
                <Icon name="plus" size={14} />
                Add shareholder
              </button>
            </PortalSection>

            <PortalSection step={4} title="Contact and submit" hint="Where we send updates about this application.">
              <div className="field portal-email">
                <label className="field-label" htmlFor="contact-email">
                  Contact email
                </label>
                <input
                  id="contact-email"
                  className="input"
                  type="email"
                  placeholder="founder@example.test"
                  value={company.contact_email}
                  onChange={(event) => updateCompany('contact_email', event.target.value)}
                />
              </div>

              {attempted && problems.length > 0 && (
                <ul className="portal-problems" role="alert">
                  {problems.map((problem) => (
                    <li key={problem}>
                      <Icon name="alert" size={13} />
                      {problem}
                    </li>
                  ))}
                </ul>
              )}
              {submitError && (
                <p className="field-error" role="alert">
                  Submission failed: {submitError}
                </p>
              )}

              <div className="portal-submit-row">
                <p className="muted">By submitting you confirm the details match the shareholders&apos; passports.</p>
                <button type="submit" className="btn btn-primary btn-lg" data-testid="portal-submit" disabled={submitting}>
                  {submitting ? <span className="spinner" /> : null}
                  Submit application
                </button>
              </div>
            </PortalSection>
          </form>
        )}
      </div>
    </div>
  )
}

function PortalSection({
  step,
  title,
  hint,
  aside,
  children,
}: {
  step: number
  title: string
  hint: string
  aside?: ReactNode
  children: ReactNode
}) {
  return (
    <section className="portal-section" aria-labelledby={`portal-step-${step}`}>
      <header className="portal-section-head">
        <span className="portal-step">{step}</span>
        <div className="portal-section-title">
          <h2 id={`portal-step-${step}`}>{title}</h2>
          <p>{hint}</p>
        </div>
        {aside}
      </header>
      <div className="portal-section-body">{children}</div>
    </section>
  )
}
