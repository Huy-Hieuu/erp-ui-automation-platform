import { api, type FieldReading, type FieldSource, type Shareholder } from '../../api'
import { Chip } from '../../components/Chip'
import { ConfidenceBar } from '../../components/ConfidenceBar'
import { Icon } from '../../components/Icon'
import { formatDate, humanize, initials } from '../../lib/format'
import { FIELD_LABEL, FIELD_ORDER } from '../../lib/meta'

const SOURCE_LABEL: Record<FieldSource, string> = { mrz: 'MRZ', viz: 'VIZ', azure: 'Azure' }
const SOURCE_TITLE: Record<FieldSource, string> = {
  mrz: 'Machine readable zone (check-digit protected)',
  viz: 'Visual inspection zone (printed text)',
  azure: 'Azure Document Intelligence',
}
const PROVIDER_LABEL: Record<string, string> = { tesseract: 'Tesseract OCR', azure: 'Azure Document Intelligence' }
const DATE_FIELDS: Partial<Record<string, true>> = { date_of_birth: true, expiry_date: true }

/** Extracted field name -> what the applicant typed on the form. */
function declaredValue(shareholder: Shareholder, field: string): string | null {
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

function fieldRank(name: string): number {
  const index = FIELD_ORDER.indexOf(name)
  return index === -1 ? FIELD_ORDER.length : index
}

export function ShareholderCard({ shareholder }: { shareholder: Shareholder }) {
  const { document } = shareholder
  const fields = document ? [...document.fields].sort((a, b) => fieldRank(a.name) - fieldRank(b.name)) : []

  return (
    <article className="card shareholder">
      <header className="shareholder-head">
        <span className="avatar" aria-hidden="true">
          {initials(shareholder.full_name)}
        </span>
        <div className="shareholder-id">
          <h3 className="shareholder-name">{shareholder.full_name}</h3>
          <p className="shareholder-meta">
            <span>{shareholder.nationality}</span>
            <span className="mono">{shareholder.passport_number}</span>
            <span>Born {formatDate(shareholder.date_of_birth)}</span>
            <span>Expires {formatDate(shareholder.passport_expiry)}</span>
          </p>
        </div>
        <div className="shareholder-share">
          <span className="shareholder-share-value">{shareholder.share_percent}%</span>
          <span className="shareholder-share-label">of shares</span>
        </div>
      </header>

      {document ? (
        <div className="shareholder-doc">
          <div className="doc-aside">
            <a
              className="passport-thumb"
              href={api.documentImageUrl(document.id)}
              target="_blank"
              rel="noreferrer"
              title="Open passport image"
            >
              <img src={api.documentImageUrl(document.id)} alt={`Passport data page of ${shareholder.full_name}`} loading="lazy" />
              <span className="passport-thumb-label">
                <Icon name="external" size={12} />
                Passport image
              </span>
            </a>
            <dl className="doc-facts">
              <div>
                <dt>Reader</dt>
                <dd>{PROVIDER_LABEL[document.provider] ?? document.provider}</dd>
              </div>
              <div>
                <dt>Overall</dt>
                <dd>
                  <ConfidenceBar value={document.overall_confidence} label="Overall document confidence" compact />
                </dd>
              </div>
            </dl>
          </div>

          <div className="doc-main">
            <table className="field-table">
              <thead>
                <tr>
                  <th>Field</th>
                  <th>Extracted value</th>
                  <th>Source</th>
                  <th>Check digit</th>
                  <th>Confidence</th>
                </tr>
              </thead>
              <tbody>
                {fields.map((field) => (
                  <FieldRow key={field.name} field={field} declared={declaredValue(shareholder, field.name)} />
                ))}
              </tbody>
            </table>

            {document.mrz && (
              <div className="mrz">
                <div className="mrz-head">
                  <span className="mrz-title">Machine readable zone</span>
                  <Chip tone={document.mrz.valid ? 'green' : 'red'} size="sm">
                    <Icon name={document.mrz.valid ? 'check' : 'x'} size={11} strokeWidth={2.5} />
                    {document.mrz.valid ? 'All check digits valid' : 'Check digit mismatch'}
                  </Chip>
                </div>
                <pre className="mrz-lines">{document.mrz.lines.join('\n')}</pre>
                <ul className="mrz-checks">
                  {Object.entries(document.mrz.checks).map(([name, ok]) => (
                    <li key={name} className={ok ? 'is-ok' : 'is-bad'}>
                      <Icon name={ok ? 'check' : 'x'} size={12} strokeWidth={2.5} />
                      {humanize(name)}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {document.warnings.length > 0 && (
              <ul className="doc-warnings">
                {document.warnings.map((warning) => (
                  <li key={warning}>
                    <Icon name="alert" size={14} />
                    {warning}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      ) : (
        <p className="shareholder-nodoc">
          <Icon name="image" />
          No passport image was uploaded for this shareholder; details were typed by the applicant.
        </p>
      )}
    </article>
  )
}

function FieldRow({ field, declared }: { field: FieldReading; declared: string | null }) {
  const value = field.value ?? ''
  const mismatch = declared !== null && value !== '' && declared.trim().toUpperCase() !== value.trim().toUpperCase()
  const shown = DATE_FIELDS[field.name] && field.value ? formatDate(field.value) : field.value

  return (
    <tr className={mismatch ? 'is-mismatch' : undefined}>
      <th scope="row">{FIELD_LABEL[field.name] ?? humanize(field.name)}</th>
      <td>
        {shown ? <span className="field-value">{shown}</span> : <span className="subtle">Not read</span>}
        {mismatch && (
          <span className="field-mismatch" title="The value typed on the form differs from the document">
            <Icon name="alert" size={12} />
            Form: {DATE_FIELDS[field.name] ? formatDate(declared) : declared}
          </span>
        )}
      </td>
      <td>
        <span className={`source-badge source-${field.source}`} title={SOURCE_TITLE[field.source]}>
          {SOURCE_LABEL[field.source] ?? field.source}
        </span>
      </td>
      <td>
        {field.check_digit_valid === true && (
          <span className="check-digit is-ok" title="Check digit valid">
            <Icon name="check" size={13} strokeWidth={2.5} />
            Valid
          </span>
        )}
        {field.check_digit_valid === false && (
          <span className="check-digit is-bad" title="Check digit does not match">
            <Icon name="x" size={13} strokeWidth={2.5} />
            Invalid
          </span>
        )}
        {(field.check_digit_valid === null || field.check_digit_valid === undefined) && <span className="subtle">-</span>}
      </td>
      <td>
        <ConfidenceBar value={field.confidence} label={`${FIELD_LABEL[field.name] ?? field.name} confidence`} compact />
      </td>
    </tr>
  )
}
