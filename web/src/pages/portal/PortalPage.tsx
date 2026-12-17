import { useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { api, type Activity, type Catalog, type CreatedApplication, type NewApplication, type PassportSample } from '../../api'
import { Chip } from '../../components/Chip'
import { confidenceLevel } from '../../components/ConfidenceBar'
import { BrandMark, GuillocheBand } from '../../components/Guilloche'
import { Icon } from '../../components/Icon'
import { ErrorBanner } from '../../components/States'
import { formatDate, formatNumber, formatPercent, humanize } from '../../lib/format'
import { usePolling } from '../../lib/hooks'
import { useTheme } from '../../lib/theme'
import { NameCheck } from './NameCheck'
import { ShareholderEditor } from './ShareholderEditor'
import {
  EMPTY_COMPANY,
  STEPS,
  emptyShareholder,
  firstInvalidStep,
  sharesComplete,
  totalShare,
  validateStep,
  type CompanyDraft,
  type ShareholderDraft,
  type StepErrors,
  type WizardDraft,
} from './wizard'
import './portal.css'

const NO_ERRORS: StepErrors = {}

export function PortalPage() {
  const catalog = usePolling('catalog', (signal) => api.catalog(signal), null)
  const samples = usePolling('passport-samples', (signal) => api.passportSamples(signal), null)
  const [created, setCreated] = useState<{ application: CreatedApplication; email: string } | null>(null)
  // Remounting the wizard is the reset: a fresh draft and a fresh idempotency key.
  const [session, setSession] = useState(0)

  return (
    <div className="portal">
      <PortalHeader />
      <main className="portal-main">
        {created ? (
          <SuccessScreen
            application={created.application}
            email={created.email}
            onRestart={() => {
              setCreated(null)
              setSession((value) => value + 1)
              window.scrollTo(0, 0)
            }}
          />
        ) : (
          <>
            <div className="portal-intro">
              <h1>Register a company</h1>
              <p>Four short steps. Add each shareholder&apos;s passport and we fill in their details for you.</p>
            </div>
            {catalog.error && <ErrorBanner error={catalog.error} onRetry={catalog.reload} />}
            {catalog.loading && <WizardSkeleton />}
            {catalog.data && (
              <Wizard
                key={session}
                catalog={catalog.data}
                samples={samples.data}
                onCreated={(application, email) => {
                  setCreated({ application, email })
                  window.scrollTo(0, 0)
                }}
              />
            )}
          </>
        )}
      </main>
      <footer className="portal-footer">
        <p>Utopia is a fictional state. Every company, person and passport on this site is made up for a demo.</p>
      </footer>
    </div>
  )
}

function PortalHeader() {
  const [theme, toggleTheme] = useTheme()
  return (
    <header className="portal-header">
      <GuillocheBand className="portal-guilloche" />
      <div className="portal-bar">
        <Link to="/portal" className="portal-brand">
          <span className="portal-mark">
            <BrandMark size={30} />
          </span>
          <span className="portal-brand-text">
            <strong>Utopia Companies Registry</strong>
            <span>Online company registration</span>
          </span>
        </Link>
        <div className="portal-bar-actions">
          <Link to="/" className="portal-desk-link">
            <Icon name="monitor" size={14} />
            Registry Desk
          </Link>
          <button
            type="button"
            className="icon-btn"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
            title={theme === 'dark' ? 'Light theme' : 'Dark theme'}
          >
            <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={16} />
          </button>
        </div>
      </div>
    </header>
  )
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

interface WizardProps {
  catalog: Catalog
  samples: PassportSample[] | undefined
  onCreated: (application: CreatedApplication, email: string) => void
}

function Wizard({ catalog, samples, onCreated }: WizardProps) {
  const [company, setCompany] = useState<CompanyDraft>(() => ({
    ...EMPTY_COMPANY,
    legal_form: catalog.legal_forms[0]?.code ?? '',
  }))
  const [shareholders, setShareholders] = useState<ShareholderDraft[]>(() => [emptyShareholder()])
  const [step, setStep] = useState(0)
  const [reached, setReached] = useState(0)
  // Steps where Continue was pressed: their errors show inline and clear as the customer fixes them.
  const [attempted, setAttempted] = useState<Record<number, true>>({})
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  // One key per application: a double click or a retry returns the same application.
  const [idempotencyKey] = useState(() => crypto.randomUUID())
  const headingRef = useRef<HTMLHeadingElement>(null)

  const legalForms = catalog.legal_forms
  const draft: WizardDraft = { company, shareholders }
  const current = STEPS[step]!
  const errors = attempted[step] ? validateStep(current.id, draft, legalForms) : NO_ERRORS

  const updateCompany = <K extends keyof CompanyDraft>(key: K, value: CompanyDraft[K]) =>
    setCompany((previous) => ({ ...previous, [key]: value }))

  const show = (index: number) => {
    setStep(index)
    setReached((value) => Math.max(value, index))
    requestAnimationFrame(() => {
      headingRef.current?.focus({ preventScroll: true })
      document.querySelector('.wizard')?.scrollIntoView({ block: 'start', behavior: 'smooth' })
    })
  }

  const revealErrors = (index: number) => {
    setAttempted((previous) => ({ ...previous, [index]: true }))
    requestAnimationFrame(() => document.querySelector<HTMLElement>('.wizard [aria-invalid="true"]')?.focus())
  }

  /** Moves to `target`, stopping at the first earlier step that still has a problem. */
  const goTo = (target: number) => {
    for (let index = step < target ? 0 : target; index < target; index += 1) {
      const id = STEPS[index]!.id
      if (Object.keys(validateStep(id, draft, legalForms)).length > 0) {
        if (index !== step) show(index)
        revealErrors(index)
        return
      }
    }
    show(target)
  }

  const submit = async () => {
    const invalid = firstInvalidStep(draft, legalForms)
    if (invalid !== null) {
      show(invalid)
      revealErrors(invalid)
      return
    }
    const body: NewApplication = {
      company_name_en: company.name_en.trim(),
      company_name_ar: company.name_ar.trim(),
      legal_form: company.legal_form,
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
      onCreated(await api.createApplication(body, idempotencyKey), body.contact_email)
    } catch (cause) {
      setSubmitError(cause instanceof Error ? cause.message : String(cause))
      setSubmitting(false)
    }
  }

  return (
    <div className="wizard">
      <Stepper step={step} reached={reached} onSelect={goTo} />

      <form
        className="card wizard-card"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          if (current.id === 'review') void submit()
          else goTo(step + 1)
        }}
      >
        <header className="wizard-head">
          <h2 ref={headingRef} tabIndex={-1}>
            {current.title}
          </h2>
          <p>{STEP_HINT[current.id]}</p>
        </header>

        <div className="wizard-body" key={current.id}>
          {current.id === 'company' && (
            <CompanyStep company={company} legalForms={legalForms} errors={errors} onChange={updateCompany} />
          )}
          {current.id === 'business' && (
            <BusinessStep
              company={company}
              catalog={catalog}
              errors={errors}
              onChange={updateCompany}
            />
          )}
          {current.id === 'shareholders' && (
            <ShareholdersStep
              shareholders={shareholders}
              samples={samples}
              errors={errors}
              onChange={setShareholders}
            />
          )}
          {current.id === 'review' && (
            <ReviewStep draft={draft} catalog={catalog} onEdit={show} />
          )}
        </div>

        {submitError && (
          <div className="wizard-error" role="alert">
            <Icon name="xCircle" size={16} />
            <span>
              Submission failed: {submitError.replace(/\.+$/, '')}. Your details are kept, you can try again safely.
            </span>
          </div>
        )}

        <footer className="wizard-foot">
          {step > 0 ? (
            <button type="button" className="btn" onClick={() => show(step - 1)}>
              <Icon name="chevronLeft" size={15} />
              Back
            </button>
          ) : (
            <span />
          )}
          {current.id === 'review' ? (
            <button type="submit" className="btn btn-primary btn-lg" data-testid="portal-submit" disabled={submitting}>
              {submitting && <span className="spinner" />}
              Submit application
            </button>
          ) : (
            <button type="submit" className="btn btn-primary btn-lg">
              Continue
              <Icon name="chevronRight" size={15} />
            </button>
          )}
        </footer>
      </form>
    </div>
  )
}

const STEP_HINT: Record<(typeof STEPS)[number]['id'], string> = {
  company: 'How the company appears on the register, in English and Arabic.',
  business: 'What the company will do, its share capital and where we send updates.',
  shareholders: 'Everyone who owns shares. Add a passport and we fill in the details; you can still edit them.',
  review: 'Check everything once more. You can go back to any step without losing what you entered.',
}

function Stepper({ step, reached, onSelect }: { step: number; reached: number; onSelect: (index: number) => void }) {
  const current = STEPS[step]!
  return (
    <nav className="stepper" aria-label="Application steps">
      <ol className="stepper-list">
        {STEPS.map((item, index) => {
          const state = index === step ? 'current' : index < reached ? 'done' : index === reached ? 'open' : 'todo'
          const clickable = index <= reached && index !== step
          return (
            <li key={item.id} className={`stepper-item is-${state}`}>
              <button
                type="button"
                className="stepper-button"
                disabled={!clickable}
                aria-current={index === step ? 'step' : undefined}
                onClick={() => onSelect(index)}
              >
                <span className="stepper-dot" aria-hidden="true">
                  {state === 'done' ? <Icon name="check" size={13} strokeWidth={2.6} /> : index + 1}
                </span>
                <span className="stepper-text">
                  <span className="stepper-count">Step {index + 1}</span>
                  <span className="stepper-title">{item.title}</span>
                </span>
              </button>
            </li>
          )
        })}
      </ol>
      <div className="stepper-compact" aria-hidden="true">
        <div className="stepper-compact-text">
          <strong>{current.title}</strong>
          <span>
            {step + 1} of {STEPS.length}
          </span>
        </div>
        <div className="stepper-compact-bar">
          {STEPS.map((item, index) => (
            <span key={item.id} className={index <= step ? 'is-filled' : undefined} />
          ))}
        </div>
      </div>
    </nav>
  )
}

function FieldError({ id, message }: { id: string; message: string | undefined }) {
  if (!message) return null
  return (
    <span id={id} className="field-error">
      {message}
    </span>
  )
}

interface CompanyStepProps {
  company: CompanyDraft
  legalForms: Catalog['legal_forms']
  errors: StepErrors
  onChange: <K extends keyof CompanyDraft>(key: K, value: CompanyDraft[K]) => void
}

function CompanyStep({ company, legalForms, errors, onChange }: CompanyStepProps) {
  const selected = legalForms.find((form) => form.code === company.legal_form)
  const suffix = selected?.suffix
  return (
    <div className="step-stack">
      <fieldset className="form-block">
        <legend className="field-label">Legal form</legend>
        <div className="legal-forms" role="radiogroup" aria-invalid={errors.legal_form ? true : undefined}>
          {legalForms.map((form) => (
            <label key={form.code} className={form.code === company.legal_form ? 'legal-form is-selected' : 'legal-form'}>
              <input
                type="radio"
                name="legal-form"
                className="visually-hidden"
                value={form.code}
                checked={form.code === company.legal_form}
                onChange={() => onChange('legal_form', form.code)}
              />
              <span className="legal-form-radio" aria-hidden="true" />
              <span className="legal-form-text">
                <strong>{form.name}</strong>
                <span>
                  {form.suffix ? `Name ends with ${form.suffix}.` : 'No name suffix.'} Minimum capital{' '}
                  {formatNumber(form.min_capital)}.
                </span>
              </span>
            </label>
          ))}
        </div>
        <FieldError id="legal-form-error" message={errors.legal_form} />
      </fieldset>

      <div className="form-grid">
        <div className="field">
          <label className="field-label" htmlFor="name-en">
            Name in English
          </label>
          <input
            id="name-en"
            className="input"
            placeholder={`Blue Harbor Logistics${suffix ? ` ${suffix}` : ''}`}
            value={company.name_en}
            autoComplete="organization"
            aria-invalid={errors.name_en ? true : undefined}
            aria-describedby={errors.name_en ? 'name-en-error' : 'name-en-hint'}
            onChange={(event) => onChange('name_en', event.target.value)}
          />
          {errors.name_en ? (
            <FieldError id="name-en-error" message={errors.name_en} />
          ) : (
            <span id="name-en-hint" className="field-hint">
              {suffix ? <>Should end with &quot;{suffix}&quot;.</> : 'No suffix needed for this legal form.'}
            </span>
          )}
        </div>
        <div className="field">
          <label className="field-label" htmlFor="name-ar">
            Name in Arabic
          </label>
          <input
            id="name-ar"
            className="input arabic"
            dir="rtl"
            lang="ar"
            placeholder="بلو هاربر للخدمات اللوجستية ذ.م.م"
            value={company.name_ar}
            aria-invalid={errors.name_ar ? true : undefined}
            aria-describedby={errors.name_ar ? 'name-ar-error' : undefined}
            onChange={(event) => onChange('name_ar', event.target.value)}
          />
          <FieldError id="name-ar-error" message={errors.name_ar} />
        </div>
      </div>

      {company.name_en.trim() ? (
        <NameCheck
          request={{ name_en: company.name_en.trim(), name_ar: company.name_ar.trim(), legal_form: company.legal_form }}
        />
      ) : (
        <p className="name-check-idle">
          <Icon name="search" size={14} />
          We check the name against the register as you type.
        </p>
      )}
    </div>
  )
}

interface BusinessStepProps {
  company: CompanyDraft
  catalog: Catalog
  errors: StepErrors
  onChange: <K extends keyof CompanyDraft>(key: K, value: CompanyDraft[K]) => void
}

function BusinessStep({ company, catalog, errors, onChange }: BusinessStepProps) {
  const legalForm = catalog.legal_forms.find((form) => form.code === company.legal_form)
  const toggle = (code: string) =>
    onChange(
      'activities',
      company.activities.includes(code)
        ? company.activities.filter((value) => value !== code)
        : [...company.activities, code],
    )

  return (
    <div className="step-stack">
      <fieldset className="form-block" aria-describedby={errors.activities ? 'activities-error' : undefined}>
        <legend className="field-label">
          Business activities <span className="count-pill">{company.activities.length} selected</span>
        </legend>
        <div className="activity-groups">
          {groupActivities(catalog.activities).map(([group, activities]) => (
            <div key={group} className="activity-group">
              <span className="activity-group-name">{humanize(group)}</span>
              <div className="activity-options">
                {activities.map((activity) => {
                  const selected = company.activities.includes(activity.code)
                  return (
                    <button
                      key={activity.code}
                      type="button"
                      className={selected ? 'activity-option is-selected' : 'activity-option'}
                      aria-pressed={selected}
                      aria-invalid={errors.activities ? true : undefined}
                      onClick={() => toggle(activity.code)}
                    >
                      <span className="activity-check" aria-hidden="true">
                        {selected && <Icon name="check" size={11} strokeWidth={3} />}
                      </span>
                      <span className="activity-name">{activity.name}</span>
                      <span className="activity-code mono">{activity.code}</span>
                      {activity.requires_approval && (
                        <span className="activity-flag" title="Needs approval from a sector authority">
                          <Icon name="shield" size={12} />
                          Approval
                        </span>
                      )}
                    </button>
                  )
                })}
              </div>
            </div>
          ))}
        </div>
        <FieldError id="activities-error" message={errors.activities} />
      </fieldset>

      <div className="form-grid">
        <div className="field">
          <label className="field-label" htmlFor="capital">
            Share capital
          </label>
          <input
            id="capital"
            className="input num"
            inputMode="numeric"
            autoComplete="off"
            placeholder="150,000"
            value={company.capital ? formatNumber(Number(company.capital)) : ''}
            aria-invalid={errors.capital ? true : undefined}
            aria-describedby={errors.capital ? 'capital-error' : 'capital-hint'}
            onChange={(event) => onChange('capital', event.target.value.replace(/\D/g, '').replace(/^0+/, '').slice(0, 15))}
          />
          {errors.capital ? (
            <FieldError id="capital-error" message={errors.capital} />
          ) : (
            legalForm && (
              <span id="capital-hint" className="field-hint">
                At least {formatNumber(legalForm.min_capital)} for a {legalForm.name}.
              </span>
            )
          )}
        </div>
        <div className="field">
          <label className="field-label" htmlFor="contact-email">
            Contact email
          </label>
          <input
            id="contact-email"
            className="input"
            type="email"
            autoComplete="email"
            placeholder="founder@blueharbor.com"
            value={company.contact_email}
            aria-invalid={errors.contact_email ? true : undefined}
            aria-describedby={errors.contact_email ? 'contact-email-error' : 'contact-email-hint'}
            onChange={(event) => onChange('contact_email', event.target.value)}
          />
          {errors.contact_email ? (
            <FieldError id="contact-email-error" message={errors.contact_email} />
          ) : (
            <span id="contact-email-hint" className="field-hint">
              We send updates and the registrar&apos;s decision here.
            </span>
          )}
        </div>
      </div>
    </div>
  )
}

interface ShareholdersStepProps {
  shareholders: ShareholderDraft[]
  samples: PassportSample[] | undefined
  errors: StepErrors
  onChange: (update: (current: ShareholderDraft[]) => ShareholderDraft[]) => void
}

function ShareholdersStep({ shareholders, samples, errors, onChange }: ShareholdersStepProps) {
  const total = totalShare(shareholders)
  const complete = sharesComplete(shareholders)
  const status = complete
    ? 'All shares allocated'
    : total < 100
      ? `${formatNumber(Math.round((100 - total) * 100) / 100)}% left to allocate`
      : `${formatNumber(Math.round((total - 100) * 100) / 100)}% over`

  return (
    <div className="sh-list">
      {shareholders.map((draft, index) => (
        <ShareholderEditor
          key={draft.key}
          index={index}
          draft={draft}
          errors={errors}
          samples={samples}
          canRemove={shareholders.length > 1}
          onChange={(update) => onChange((current) => current.map((item) => (item.key === draft.key ? update(item) : item)))}
          onRemove={() => onChange((current) => current.filter((item) => item.key !== draft.key))}
        />
      ))}

      <div className="sh-foot">
        <button type="button" className="btn" onClick={() => onChange((current) => [...current, emptyShareholder()])}>
          <Icon name="plus" size={14} />
          Add shareholder
        </button>
        <div
          className={`share-total ${complete ? 'is-ok' : total > 100 ? 'is-over' : 'is-open'}`}
          role="status"
          aria-live="polite"
        >
          <div className="share-total-text">
            <Icon name={complete ? 'checkCircle' : 'alert'} size={15} />
            <strong className="num">{formatNumber(total)}%</strong>
            <span>of 100%</span>
            <span className="share-total-status">{status}</span>
          </div>
          <div className="share-total-track" aria-hidden="true">
            <span style={{ width: `${Math.min(100, total)}%` }} />
          </div>
        </div>
      </div>
      {(errors.shares_total || errors.shareholders) && (
        <p className="field-error sh-total-error" role="alert">
          {errors.shareholders ?? errors.shares_total}
        </p>
      )}
    </div>
  )
}

function ReviewStep({ draft, catalog, onEdit }: { draft: WizardDraft; catalog: Catalog; onEdit: (step: number) => void }) {
  const { company, shareholders } = draft
  const legalForm = catalog.legal_forms.find((form) => form.code === company.legal_form)
  const activities = company.activities.map(
    (code) => catalog.activities.find((activity) => activity.code === code) ?? { code, name: code, group: '', requires_approval: false },
  )

  return (
    <div className="review">
      <ReviewSection title="Company name" onEdit={() => onEdit(0)}>
        <dl className="review-list">
          <ReviewItem label="English">{company.name_en}</ReviewItem>
          <ReviewItem label="Arabic">
            <span className="arabic" dir="rtl" lang="ar">
              {company.name_ar}
            </span>
          </ReviewItem>
          <ReviewItem label="Legal form">{legalForm?.name ?? company.legal_form}</ReviewItem>
        </dl>
      </ReviewSection>

      <ReviewSection title="Business details" onEdit={() => onEdit(1)}>
        <dl className="review-list">
          <ReviewItem label="Activities">
            <ul className="review-activities">
              {activities.map((activity) => (
                <li key={activity.code}>
                  <span className="mono">{activity.code}</span>
                  {activity.name}
                  {activity.requires_approval && (
                    <Chip tone="warn" size="sm">
                      Needs approval
                    </Chip>
                  )}
                </li>
              ))}
            </ul>
          </ReviewItem>
          <ReviewItem label="Share capital">
            <span className="num">{formatNumber(Number(company.capital))}</span>
          </ReviewItem>
          <ReviewItem label="Contact email">{company.contact_email}</ReviewItem>
        </dl>
      </ReviewSection>

      <ReviewSection title={`Shareholders (${shareholders.length})`} onEdit={() => onEdit(2)}>
        <ul className="review-shareholders">
          {shareholders.map((shareholder) => (
            <li key={shareholder.key}>
              <div className="review-sh-main">
                <strong className="truncate" title={shareholder.values.full_name}>
                  {shareholder.values.full_name}
                </strong>
                <span className="review-sh-meta">
                  <span className="mono">{shareholder.values.nationality}</span>
                  <span className="mono">{shareholder.values.passport_number}</span>
                  <span>Born {formatDate(shareholder.values.date_of_birth)}</span>
                  <span>Expires {formatDate(shareholder.values.passport_expiry)}</span>
                </span>
              </div>
              <PassportStatus shareholder={shareholder} />
              <span className="review-sh-share num">{formatNumber(Number(shareholder.share_percent))}%</span>
            </li>
          ))}
        </ul>
      </ReviewSection>

      <p className="review-note">
        <Icon name="shield" size={14} />
        By submitting you confirm the details match the shareholders&apos; passports.
      </p>
    </div>
  )
}

function PassportStatus({ shareholder }: { shareholder: ShareholderDraft }) {
  if (shareholder.overall_confidence === null) {
    return (
      <Chip tone="neutral" size="sm">
        No passport added
      </Chip>
    )
  }
  const level = confidenceLevel(shareholder.overall_confidence)
  return (
    <Chip tone={level === 'high' ? 'ok' : level === 'medium' ? 'warn' : 'fail'} size="sm" title={shareholder.warnings.join('\n') || undefined}>
      <Icon name="passport" size={12} />
      {level === 'high' ? 'Passport read' : 'Passport needs a check'} {formatPercent(shareholder.overall_confidence)}
    </Chip>
  )
}

function ReviewSection({ title, onEdit, children }: { title: string; onEdit: () => void; children: ReactNode }) {
  return (
    <section className="review-section">
      <header className="review-section-head">
        <h3>{title}</h3>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onEdit}>
          Edit
        </button>
      </header>
      {children}
    </section>
  )
}

function ReviewItem({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="review-item">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}

function SuccessScreen({
  application,
  email,
  onRestart,
}: {
  application: CreatedApplication
  email: string
  onRestart: () => void
}) {
  return (
    <div className="card success">
      <span className="success-icon">
        <Icon name="check" size={26} strokeWidth={2.4} />
      </span>
      <h1>Application submitted</h1>
      <p className="success-lead">Keep this reference for any question about your registration.</p>
      <p className="success-reference mono" data-testid="portal-reference">
        {application.reference}
      </p>

      <ol className="success-steps">
        <li>
          <span className="success-step-icon">
            <Icon name="bot" size={16} />
          </span>
          <div>
            <strong>Entered into the registry system</strong>
            <span>A robot types your application into the registry&apos;s ERP within a minute or two.</span>
          </div>
        </li>
        <li>
          <span className="success-step-icon">
            <Icon name="gavel" size={16} />
          </span>
          <div>
            <strong>Reviewed by a registrar</strong>
            <span>They check the name, activities and passports, helped by automatic checks.</span>
          </div>
        </li>
        <li>
          <span className="success-step-icon">
            <Icon name="mail" size={16} />
          </span>
          <div>
            <strong>Decision by email</strong>
            <span>
              We write to <span className="success-email">{email}</span> once a decision is made.
            </span>
          </div>
        </li>
      </ol>

      <div className="success-actions">
        <button type="button" className="btn btn-lg" onClick={onRestart}>
          <Icon name="plus" size={15} />
          Start another application
        </button>
        <Link to={`/applications/${application.id}`} className="btn btn-lg btn-primary">
          <Icon name="monitor" size={15} />
          View in Registry Desk
        </Link>
      </div>
    </div>
  )
}

function WizardSkeleton() {
  return (
    <div className="wizard" aria-busy="true" aria-label="Loading the application form">
      <div className="skeleton wizard-skeleton-stepper" />
      <div className="card wizard-card">
        <div className="wizard-head">
          <div className="skeleton" style={{ width: 180, height: 22 }} />
          <div className="skeleton" style={{ width: 360, maxWidth: '100%', height: 14, marginTop: 10 }} />
        </div>
        <div className="wizard-body">
          <div className="skeleton" style={{ height: 220 }} />
        </div>
      </div>
    </div>
  )
}
