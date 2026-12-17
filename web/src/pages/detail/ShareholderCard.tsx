import { useRef } from 'react'
import { api, type DocumentSummary, type FieldReading, type Shareholder } from '../../api'
import { ConfidenceBar } from '../../components/ConfidenceBar'
import { Icon } from '../../components/Icon'
import { MRZ_CHECK_DIGITS, MrzStrip } from '../../components/MrzStrip'
import { formatDate, humanize, initials } from '../../lib/format'
import { FIELD_LABEL, FIELD_ORDER } from '../../lib/meta'

const PROVIDER_LABEL: Record<string, string> = { tesseract: 'Tesseract OCR', azure: 'Azure Document Intelligence' }
const DATE_FIELDS: Partial<Record<string, true>> = { date_of_birth: true, expiry_date: true }
const MONO_FIELDS: Partial<Record<string, true>> = { passport_number: true }

type Match = 'match' | 'mismatch' | 'unread' | 'none'

interface ComparisonRow {
  key: string
  label: string
  form: string | null
  passport: string | null
  confidence: number
  match: Match
}

const normalize = (value: string) => value.trim().replace(/\s+/g, ' ').toUpperCase()

/** Extracted field name -> what the applicant typed on the form. */
function formValue(shareholder: Shareholder, field: string): string | null {
  switch (field) {
    case 'passport_number':
      return shareholder.passport_number
    case 'nationality':
      return shareholder.nationality
    case 'date_of_birth':
      return shareholder.date_of_birth
    case 'expiry_date':
      return shareholder.passport_expiry
    default:
      return null
  }
}

function compare(form: string | null, passport: string | null): Match {
  if (!passport) return 'unread'
  if (form === null) return 'none'
  return normalize(form) === normalize(passport) ? 'match' : 'mismatch'
}

/**
 * One row per thing the registrar compares. The form has a single full name while the passport
 * splits it, so given names and surname are joined into one "Full name" row.
 */
function comparisonRows(shareholder: Shareholder, document: DocumentSummary): ComparisonRow[] {
  const byName = new Map(document.fields.map((field) => [field.name, field]))
  const given = byName.get('given_names')
  const surname = byName.get('surname')
  const rows: ComparisonRow[] = []

  if (given || surname) {
    const passport = [given?.value, surname?.value].filter(Boolean).join(' ') || null
    rows.push({
      key: 'full_name',
      label: 'Full name',
      form: shareholder.full_name,
      passport,
      confidence: Math.min(given?.confidence ?? 1, surname?.confidence ?? 1),
      match: compare(shareholder.full_name, passport),
    })
  }

  const rest = document.fields
    .filter((field) => field.name !== 'given_names' && field.name !== 'surname')
    .sort((a, b) => rank(a) - rank(b))
  for (const field of rest) {
    const form = formValue(shareholder, field.name)
    rows.push({
      key: field.name,
      label: FIELD_LABEL[field.name] ?? humanize(field.name),
      form,
      passport: field.value,
      confidence: field.confidence,
      match: compare(form, field.value),
    })
  }
  return rows
}

function rank(field: FieldReading): number {
  const index = FIELD_ORDER.indexOf(field.name)
  return index === -1 ? FIELD_ORDER.length : index
}

/** "MRZ check digit failed for date_of_birth" -> "MRZ check digit failed for date of birth". */
function readableWarning(warning: string): string {
  return warning.replace(/\b[a-z]+(?:_[a-z]+)*\b/g, (key) => {
    const label = FIELD_LABEL[key] ?? MRZ_CHECK_DIGITS[key]?.label
    return label ? label.toLowerCase() : key.replace(/_/g, ' ')
  })
}

export function Shareholders({ shareholders }: { shareholders: Shareholder[] }) {
  const total = shareholders.reduce((sum, shareholder) => sum + shareholder.share_percent, 0)
  return (
    <section className="card" aria-labelledby="shareholders-title">
      <header className="card-header">
        <h2 id="shareholders-title" className="card-title">
          <Icon name="users" />
          Shareholders
          <span className="count-pill">{shareholders.length}</span>
        </h2>
        <span className="card-meta">Form compared with what was read from each passport</span>
      </header>
      {shareholders.length === 0 ? (
        <div className="card-body">
          <p className="muted">No shareholders on this application.</p>
        </div>
      ) : (
        <div className="holders">
          {shareholders.map((shareholder) => (
            <ShareholderRow key={shareholder.id} shareholder={shareholder} />
          ))}
        </div>
      )}
      {shareholders.length > 1 && Math.round(total) !== 100 && (
        <p className="holders-total">Shares add up to {Math.round(total * 100) / 100}%, not 100%.</p>
      )}
    </section>
  )
}

function ShareholderRow({ shareholder }: { shareholder: Shareholder }) {
  const { document } = shareholder
  const rows = document ? comparisonRows(shareholder, document) : []

  return (
    <article className="holder" aria-label={shareholder.full_name}>
      <header className="holder-head">
        <span className="holder-avatar" aria-hidden="true">
          {initials(shareholder.full_name)}
        </span>
        <div className="holder-id">
          <h3 className="holder-name truncate" title={shareholder.full_name}>
            {shareholder.full_name}
          </h3>
          <p className="holder-meta">
            <span className="mono">{shareholder.passport_number}</span>
            <span>{shareholder.nationality}</span>
            <span>Born {formatDate(shareholder.date_of_birth)}</span>
          </p>
        </div>
        <div className="holder-share">
          <span className="holder-share-value">{shareholder.share_percent}%</span>
          <span className="holder-share-label">of shares</span>
        </div>
      </header>

      {document ? (
        <div className="holder-doc">
          <PassportThumb document={document} name={shareholder.full_name} />
          <div className="holder-evidence">
            <ComparisonTable rows={rows} />
            {document.mrz && (
              <div className="holder-mrz">
                <p className="holder-subtitle">
                  Machine readable zone
                  <span className={document.mrz.valid ? 'mrz-verdict is-ok' : 'mrz-verdict is-bad'}>
                    <Icon name={document.mrz.valid ? 'check' : 'x'} size={12} strokeWidth={2.6} />
                    {document.mrz.valid ? 'All check digits valid' : 'Check digit failed'}
                  </span>
                </p>
                <MrzStrip lines={document.mrz.lines} checks={document.mrz.checks} />
              </div>
            )}
            {document.warnings.length > 0 && (
              <ul className="holder-warnings" aria-label="Document warnings">
                {document.warnings.map((warning) => (
                  <li key={warning}>
                    <Icon name="alert" size={14} />
                    <span>{readableWarning(warning)}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      ) : (
        <p className="holder-nodoc">
          <Icon name="image" size={15} />
          No passport uploaded. These details were typed by the applicant and could not be checked.
        </p>
      )}
    </article>
  )
}

function PassportThumb({ document, name }: { document: DocumentSummary; name: string }) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const src = api.documentImageUrl(document.id)

  return (
    <div className="holder-passport">
      <button
        ref={triggerRef}
        type="button"
        className="passport-thumb"
        onClick={() => dialogRef.current?.showModal()}
        aria-label={`Open passport of ${name}`}
      >
        <img src={src} alt="" loading="lazy" />
        <span className="passport-thumb-zoom" aria-hidden="true">
          <Icon name="search" size={13} />
          View
        </span>
      </button>
      <dl className="passport-facts">
        <div>
          <dt>Read by</dt>
          <dd>{PROVIDER_LABEL[document.provider] ?? document.provider}</dd>
        </div>
        <div>
          <dt>Overall</dt>
          <dd>
            <ConfidenceBar value={document.overall_confidence} label="Overall document confidence" compact />
          </dd>
        </div>
      </dl>

      <dialog
        ref={dialogRef}
        className="passport-dialog"
        aria-label={`Passport of ${name}`}
        onClose={() => triggerRef.current?.focus()}
        onClick={(event) => {
          if (event.target === event.currentTarget) event.currentTarget.close()
        }}
      >
        <div className="passport-dialog-head">
          <p className="passport-dialog-title">Passport of {name}</p>
          <form method="dialog">
            <button type="submit" className="icon-btn" aria-label="Close" autoFocus>
              <Icon name="x" size={18} />
            </button>
          </form>
        </div>
        <img className="passport-dialog-image" src={src} alt={`Passport data page of ${name}`} />
      </dialog>
    </div>
  )
}

const MATCH_TEXT: Record<Match, string> = {
  match: 'Matches',
  mismatch: 'Differs',
  unread: 'Not read',
  none: 'Not on form',
}

function ComparisonTable({ rows }: { rows: ComparisonRow[] }) {
  const mismatches = rows.filter((row) => row.match === 'mismatch').length
  return (
    <table className="compare">
      <caption className="visually-hidden">
        Form values compared with the passport{mismatches > 0 ? `, ${mismatches} differ` : ''}
      </caption>
      <thead>
        <tr>
          <th scope="col">Field</th>
          <th scope="col">On the form</th>
          <th scope="col">On the passport</th>
          <th scope="col">Confidence</th>
          <th scope="col">
            <span className="visually-hidden">Result</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => {
          const show = (value: string | null) => (value && DATE_FIELDS[row.key] ? formatDate(value) : value)
          const valueClass = MONO_FIELDS[row.key] ? 'compare-value mono' : 'compare-value'
          return (
            <tr key={row.key} data-match={row.match}>
              <th scope="row">{row.label}</th>
              <td data-label="Form">
                {row.form === null ? <span className="subtle">-</span> : <span className={valueClass}>{show(row.form)}</span>}
              </td>
              <td data-label="Passport">
                {row.passport ? (
                  <span className={valueClass}>{show(row.passport)}</span>
                ) : (
                  <span className="compare-unread">Not read</span>
                )}
              </td>
              <td className="compare-confidence">
                <ConfidenceBar value={row.confidence} label={`${row.label} confidence`} compact />
              </td>
              <td className="compare-result">
                <span className="compare-mark" title={MATCH_TEXT[row.match]}>
                  {row.match === 'match' && <Icon name="check" size={14} strokeWidth={2.6} />}
                  {row.match === 'mismatch' && <Icon name="x" size={14} strokeWidth={2.6} />}
                  {row.match === 'unread' && <Icon name="alert" size={14} />}
                  <span className={row.match === 'mismatch' ? 'compare-mark-text' : 'visually-hidden'}>
                    {MATCH_TEXT[row.match]}
                  </span>
                </span>
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
