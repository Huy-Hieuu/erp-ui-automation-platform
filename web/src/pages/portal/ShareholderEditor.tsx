import { useEffect, useId, useRef, useState, type DragEvent } from 'react'
import { api, type FieldReading, type FieldSource, type OcrProvider, type PassportExtraction, type PassportSample } from '../../api'
import { Chip } from '../../components/Chip'
import { ConfidenceBar, confidenceLevel } from '../../components/ConfidenceBar'
import { Icon } from '../../components/Icon'
import { MrzStrip } from '../../components/MrzStrip'
import { formatPercent, humanize } from '../../lib/format'
import type { Tone } from '../../lib/meta'
import { applyUpload, shareholderFieldKey, type DraftField, type ShareholderDraft, type StepErrors } from './wizard'

const FIELDS: { field: DraftField; label: string; type?: string; wide?: boolean; placeholder?: string; mono?: boolean }[] = [
  { field: 'full_name', label: 'Full name as in passport', wide: true, placeholder: 'AMIRA NOUR HADDAD' },
  { field: 'nationality', label: 'Nationality', placeholder: 'UTO', mono: true },
  { field: 'passport_number', label: 'Passport number', placeholder: 'X1234567', mono: true },
  { field: 'date_of_birth', label: 'Date of birth', type: 'date' },
  { field: 'passport_expiry', label: 'Passport expiry', type: 'date' },
]

const PROVIDER_LABEL: Record<OcrProvider, string> = { tesseract: 'Tesseract OCR', azure: 'Azure Document Intelligence' }
const SOURCE_LABEL: Record<FieldSource, string> = { mrz: 'MRZ', viz: 'Printed page', azure: 'Azure' }

/** Extracted fields in the order they appear on a passport data page; unknown names follow. */
const READING_ORDER = [
  'surname',
  'given_names',
  'passport_number',
  'nationality',
  'date_of_birth',
  'sex',
  'expiry_date',
  'issuing_country',
]
const READING_LABEL: Record<string, string> = {
  surname: 'Surname',
  given_names: 'Given names',
  passport_number: 'Passport number',
  nationality: 'Nationality',
  date_of_birth: 'Date of birth',
  sex: 'Sex',
  expiry_date: 'Expiry date',
  issuing_country: 'Issuing country',
}
const MONO_READINGS: Record<string, true> = { passport_number: true, nationality: true, issuing_country: true }

const SCENARIO_TONE: Record<string, Tone> = {
  clean: 'ok',
  expired: 'fail',
  bad_check_digit: 'fail',
}

interface ShareholderEditorProps {
  index: number
  draft: ShareholderDraft
  errors: StepErrors
  samples: PassportSample[] | undefined
  canRemove: boolean
  onChange: (update: (draft: ShareholderDraft) => ShareholderDraft) => void
  onRemove: () => void
}

export function ShareholderEditor({ index, draft, errors, samples, canRemove, onChange, onRemove }: ShareholderEditorProps) {
  const inputId = useId()
  // The image being read right now, shown under the scan line until the stored copy is available.
  const [scanning, setScanning] = useState<string | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const label = draft.values.full_name.trim() || `Shareholder ${index + 1}`

  const read = async (file: File, previewUrl: string) => {
    setScanning(previewUrl)
    setUploadError(null)
    try {
      const result = await api.uploadPassport(file)
      onChange((current) => applyUpload(current, result))
    } catch (cause) {
      setUploadError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setScanning(null)
    }
  }

  const readFile = async (file: File | undefined) => {
    if (!file) return
    const previewUrl = URL.createObjectURL(file)
    await read(file, previewUrl)
    URL.revokeObjectURL(previewUrl)
  }

  const readSample = async (sample: PassportSample) => {
    const url = api.passportSampleUrl(sample.file)
    setScanning(url)
    setUploadError(null)
    try {
      const response = await fetch(url)
      if (!response.ok) throw new Error(`Sample not available (${response.status})`)
      const blob = await response.blob()
      await read(new File([blob], sample.file, { type: blob.type || 'image/png' }), url)
    } catch (cause) {
      setUploadError(cause instanceof Error ? cause.message : String(cause))
      setScanning(null)
    }
  }

  const onDrop = (event: DragEvent<HTMLLabelElement>) => {
    event.preventDefault()
    setDragging(false)
    if (!scanning) void readFile(event.dataTransfer.files[0])
  }

  const setField = (field: DraftField, value: string) =>
    onChange((current) => ({
      ...current,
      values: { ...current.values, [field]: value },
      edited: current.confidence[field] === undefined ? current.edited : { ...current.edited, [field]: true },
    }))

  const imageUrl = scanning ?? (draft.document_id ? api.documentImageUrl(draft.document_id) : null)
  const shareError = errors[shareholderFieldKey(draft.key, 'share_percent')]

  return (
    <section className="sh" aria-label={label}>
      <header className="sh-head">
        <span className="sh-index">{index + 1}</span>
        <h3 className="sh-title truncate" title={label}>
          {label}
        </h3>
        {draft.extraction && <ReadChip extraction={draft.extraction} />}
        {canRemove && (
          <button type="button" className="btn btn-ghost btn-sm sh-remove" onClick={onRemove}>
            <Icon name="trash" size={13} />
            Remove
          </button>
        )}
      </header>

      <div className="sh-body">
        <div className="sh-passport">
          <label
            htmlFor={inputId}
            className={`dropzone${dragging ? ' is-dragging' : ''}${imageUrl ? ' has-image' : ''}${scanning ? ' is-scanning' : ''}`}
            onDragOver={(event) => {
              event.preventDefault()
              setDragging(true)
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            {imageUrl ? (
              <img src={imageUrl} alt={`Passport data page of ${label}`} />
            ) : (
              <span className="dropzone-empty">
                <span className="dropzone-icon">
                  <Icon name="passport" size={20} />
                </span>
                <strong>Drop a passport photo here</strong>
                <span>or click to choose an image of the data page</span>
              </span>
            )}
            {scanning && (
              <span className="scan" aria-hidden="true">
                <span className="scan-line" />
              </span>
            )}
          </label>
          <input
            id={inputId}
            className="visually-hidden"
            type="file"
            accept="image/png,image/jpeg,image/webp"
            disabled={scanning !== null}
            onChange={(event) => {
              void readFile(event.target.files?.[0])
              event.target.value = ''
            }}
          />
          <div className="sh-passport-actions" aria-live="polite">
            {scanning ? (
              <span className="sh-scanning">
                <span className="spinner" />
                Reading passport
              </span>
            ) : (
              <>
                <SamplePicker samples={samples} onPick={(sample) => void readSample(sample)} />
                {draft.document_id && (
                  <label htmlFor={inputId} className="btn btn-ghost btn-sm">
                    <Icon name="upload" size={13} />
                    Replace
                  </label>
                )}
              </>
            )}
          </div>
          {uploadError && (
            <p className="field-error" role="alert">
              Could not read this image: {uploadError}
            </p>
          )}
        </div>

        <div className="sh-fields">
          {FIELDS.map(({ field, label: fieldLabel, type, wide, placeholder, mono }) => {
            const confidence = draft.confidence[field]
            const id = `${inputId}-${field}`
            const error = errors[shareholderFieldKey(draft.key, field)]
            const low = confidence !== undefined && !draft.edited[field] && confidenceLevel(confidence) === 'low'
            return (
              <div key={field} className={wide ? 'field sh-wide' : 'field'}>
                <label className="field-label" htmlFor={id}>
                  {fieldLabel}
                </label>
                <input
                  id={id}
                  className={`input${mono ? ' mono' : ''}${low ? ' is-low' : ''}`}
                  type={type ?? 'text'}
                  placeholder={placeholder}
                  value={draft.values[field]}
                  maxLength={field === 'nationality' ? 3 : undefined}
                  aria-invalid={error ? true : undefined}
                  aria-describedby={error ? `${id}-error` : undefined}
                  onChange={(event) =>
                    setField(field, field === 'nationality' ? event.target.value.toUpperCase() : event.target.value)
                  }
                />
                {error ? (
                  <span id={`${id}-error`} className="field-error">
                    {error}
                  </span>
                ) : confidence !== undefined ? (
                  draft.edited[field] ? (
                    <span className="sh-note">
                      <Icon name="check" size={12} />
                      Edited by you
                    </span>
                  ) : (
                    <span className="sh-note">
                      {low ? 'Please check' : 'From passport'}
                      <ConfidenceBar value={confidence} label={`${fieldLabel} confidence`} compact />
                    </span>
                  )
                ) : null}
              </div>
            )
          })}
          <div className="field">
            <label className="field-label" htmlFor={`${inputId}-share`}>
              Share of company
            </label>
            <div className="input-suffix">
              <input
                id={`${inputId}-share`}
                className="input"
                type="number"
                min={0}
                max={100}
                step="0.01"
                inputMode="decimal"
                placeholder="50"
                value={draft.share_percent}
                aria-invalid={shareError ? true : undefined}
                aria-describedby={shareError ? `${inputId}-share-error` : undefined}
                onChange={(event) => {
                  const value = event.target.value
                  onChange((current) => ({ ...current, share_percent: value }))
                }}
              />
              <span aria-hidden="true">%</span>
            </div>
            {shareError && (
              <span id={`${inputId}-share-error`} className="field-error">
                {shareError}
              </span>
            )}
          </div>
        </div>
      </div>

      {draft.extraction && <OcrPreview extraction={draft.extraction} />}
    </section>
  )
}

function ReadChip({ extraction }: { extraction: PassportExtraction }) {
  const level = confidenceLevel(extraction.overall_confidence)
  const tone: Tone = level === 'high' ? 'ok' : level === 'medium' ? 'warn' : 'fail'
  return (
    <Chip tone={tone} size="sm" title="Lowest field confidence">
      <Icon name={level === 'high' ? 'checkCircle' : 'alert'} size={12} />
      {level === 'high' ? 'Passport read' : 'Check details'} {formatPercent(extraction.overall_confidence)}
    </Chip>
  )
}

function orderedReadings(fields: Record<string, FieldReading>): FieldReading[] {
  const rank = (name: string) => {
    const position = READING_ORDER.indexOf(name)
    return position === -1 ? READING_ORDER.length : position
  }
  return Object.values(fields).sort((a, b) => rank(a.name) - rank(b.name))
}

/** Everything the OCR read from the passport, so the customer sees where each value came from. */
function OcrPreview({ extraction }: { extraction: PassportExtraction }) {
  const readings = orderedReadings(extraction.fields)
  return (
    <div className="ocr">
      <div className="ocr-head">
        <h4 className="ocr-title">
          <Icon name="scan" size={15} />
          What we read
        </h4>
        <span className="ocr-meta">
          {PROVIDER_LABEL[extraction.provider]}, {readings.length} fields
        </span>
      </div>
      <div className="ocr-grid">
        <div className="ocr-mrz">
          {extraction.mrz ? (
            <MrzStrip lines={extraction.mrz.lines} checks={extraction.mrz.checks} />
          ) : (
            <p className="ocr-empty">No machine readable zone found. Values come from the printed page.</p>
          )}
          {extraction.warnings.length > 0 && (
            <ul className="ocr-warnings">
              {extraction.warnings.map((warning) => (
                <li key={warning}>
                  <Icon name="alert" size={13} />
                  {warning.replaceAll('_', ' ')}
                </li>
              ))}
            </ul>
          )}
        </div>
        <table className="ocr-fields">
          <thead>
            <tr>
              <th scope="col">Field</th>
              <th scope="col">Value</th>
              <th scope="col">Source</th>
              <th scope="col" className="ocr-confidence-head">
                Confidence
              </th>
            </tr>
          </thead>
          <tbody>
            {readings.map((reading) => {
              const low = confidenceLevel(reading.confidence) === 'low' || reading.check_digit_valid === false
              return (
                <tr key={reading.name} className={low ? 'is-low' : undefined}>
                  <th scope="row">
                    {READING_LABEL[reading.name] ?? humanize(reading.name)}
                    <span className="ocr-source-inline">{SOURCE_LABEL[reading.source]}</span>
                  </th>
                  <td className={MONO_READINGS[reading.name] ? 'mono' : undefined}>
                    <span className="truncate" title={reading.value ?? undefined}>
                      {reading.value ?? <span className="subtle">Not found</span>}
                    </span>
                  </td>
                  <td className="ocr-source">{SOURCE_LABEL[reading.source]}</td>
                  <td>
                    <ConfidenceBar value={reading.confidence} label={`${READING_LABEL[reading.name] ?? reading.name} confidence`} compact />
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function SamplePicker({ samples, onPick }: { samples: PassportSample[] | undefined; onPick: (sample: PassportSample) => void }) {
  const [open, setOpen] = useState(false)
  const menuId = useId()
  const root = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const close = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [open])

  return (
    <div
      ref={root}
      className="sample-picker"
      onKeyDown={(event) => {
        if (event.key === 'Escape') setOpen(false)
      }}
    >
      <button
        type="button"
        className="btn btn-sm"
        aria-expanded={open}
        aria-controls={menuId}
        disabled={!samples || samples.length === 0}
        onClick={() => setOpen((value) => !value)}
      >
        <Icon name="passport" size={14} />
        Use a sample passport
        <Icon name="chevronDown" size={13} />
      </button>
      {open && samples && (
        <ul id={menuId} className="sample-menu">
          {samples.map((sample) => (
            <li key={sample.file}>
              <button
                type="button"
                className="sample-option"
                onClick={() => {
                  setOpen(false)
                  onPick(sample)
                }}
              >
                <span className="sample-name truncate">{sample.name}</span>
                <span className="sample-nat mono">{sample.nationality}</span>
                <Chip tone={SCENARIO_TONE[sample.scenario] ?? 'warn'} size="sm">
                  {humanize(sample.scenario)}
                </Chip>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
