import { useId, useState, type DragEvent } from 'react'
import { api, type OcrProvider, type PassportUpload } from '../../api'
import { ConfidenceBar } from '../../components/ConfidenceBar'
import { Icon } from '../../components/Icon'
import { formatPercent } from '../../lib/format'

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
  }
}

const FIELDS: { field: DraftField; label: string; type?: string; wide?: boolean; placeholder?: string; mono?: boolean }[] = [
  { field: 'full_name', label: 'Full name (as in passport)', wide: true, placeholder: 'AMIRA NOUR HADDAD' },
  { field: 'nationality', label: 'Nationality', placeholder: 'UTO', mono: true },
  { field: 'passport_number', label: 'Passport number', placeholder: 'X1234567', mono: true },
  { field: 'date_of_birth', label: 'Date of birth', type: 'date' },
  { field: 'passport_expiry', label: 'Passport expiry', type: 'date' },
]

const PROVIDER_LABEL: Record<OcrProvider, string> = { tesseract: 'Tesseract OCR', azure: 'Azure Document Intelligence' }

interface ShareholderEditorProps {
  index: number
  draft: ShareholderDraft
  canRemove: boolean
  onChange: (update: (draft: ShareholderDraft) => ShareholderDraft) => void
  onRemove: () => void
}

export function ShareholderEditor({ index, draft, canRemove, onChange, onRemove }: ShareholderEditorProps) {
  const inputId = useId()
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)

  const upload = async (file: File | undefined) => {
    if (!file) return
    setUploading(true)
    setUploadError(null)
    try {
      const result = await api.uploadPassport(file)
      onChange((current) => applyUpload(current, result))
    } catch (cause) {
      setUploadError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setUploading(false)
    }
  }

  const onDrop = (event: DragEvent<HTMLLabelElement>) => {
    event.preventDefault()
    setDragging(false)
    void upload(event.dataTransfer.files[0])
  }

  const setField = (field: DraftField, value: string) =>
    onChange((current) => ({
      ...current,
      values: { ...current.values, [field]: value },
      edited: current.confidence[field] === undefined ? current.edited : { ...current.edited, [field]: true },
    }))

  return (
    <div className="sh-card">
      <div className="sh-head">
        <span className="sh-index">{index + 1}</span>
        <span className="sh-title">{draft.values.full_name || `Shareholder ${index + 1}`}</span>
        {canRemove && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={onRemove}>
            <Icon name="trash" size={13} />
            Remove
          </button>
        )}
      </div>

      <div className="sh-grid">
        <div className="sh-upload">
          <label
            htmlFor={inputId}
            className={`dropzone${dragging ? ' is-dragging' : ''}${draft.document_id ? ' has-image' : ''}`}
            onDragOver={(event) => {
              event.preventDefault()
              setDragging(true)
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            {draft.document_id ? (
              <img src={api.documentImageUrl(draft.document_id)} alt={`Passport of shareholder ${index + 1}`} />
            ) : (
              <span className="dropzone-empty">
                <span className="dropzone-icon">
                  <Icon name="upload" size={18} />
                </span>
                <strong>Upload passport</strong>
                <span>Photo of the data page. We fill in the details for you.</span>
              </span>
            )}
            {uploading && (
              <span className="dropzone-busy">
                <span className="spinner" />
                Reading passport...
              </span>
            )}
          </label>
          <input
            id={inputId}
            className="visually-hidden"
            type="file"
            accept="image/png,image/jpeg,image/webp"
            onChange={(event) => {
              void upload(event.target.files?.[0])
              event.target.value = ''
            }}
          />
          {draft.provider && draft.overall_confidence !== null && (
            <p className="sh-read">
              <Icon name="sparkle" size={12} strokeWidth={0} fill="currentColor" />
              Read by {PROVIDER_LABEL[draft.provider]} · {formatPercent(draft.overall_confidence)} overall
            </p>
          )}
          {draft.document_id && (
            <label htmlFor={inputId} className="sh-replace">
              Replace image
            </label>
          )}
          {uploadError && <p className="field-error">Upload failed: {uploadError}</p>}
          {draft.warnings.map((warning) => (
            <p key={warning} className="sh-warning">
              <Icon name="alert" size={12} />
              {warning}
            </p>
          ))}
        </div>

        <div className="sh-fields">
          {FIELDS.map(({ field, label, type, wide, placeholder, mono }) => {
            const confidence = draft.confidence[field]
            const id = `${inputId}-${field}`
            return (
              <div key={field} className={wide ? 'field sh-wide' : 'field'}>
                <label className="field-label" htmlFor={id}>
                  {label}
                </label>
                <input
                  id={id}
                  className={mono ? 'input mono-input' : 'input'}
                  type={type ?? 'text'}
                  placeholder={placeholder}
                  value={draft.values[field]}
                  maxLength={field === 'nationality' ? 3 : undefined}
                  onChange={(event) =>
                    setField(field, field === 'nationality' ? event.target.value.toUpperCase() : event.target.value)
                  }
                />
                {confidence !== undefined &&
                  (draft.edited[field] ? (
                    <span className="sh-edited">
                      <Icon name="check" size={12} />
                      Edited by you
                    </span>
                  ) : (
                    <span className="sh-confidence">
                      <span>From passport</span>
                      <ConfidenceBar value={confidence} label={`${label} confidence`} compact />
                    </span>
                  ))}
              </div>
            )
          })}
          <div className="field">
            <label className="field-label" htmlFor={`${inputId}-share`}>
              Share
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
                onChange={(event) => {
                  const value = event.target.value
                  onChange((current) => ({ ...current, share_percent: value }))
                }}
              />
              <span>%</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
