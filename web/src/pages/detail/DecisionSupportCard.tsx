import type { DecisionSupport, Risk } from '../../api'
import { Chip, RecommendationChip } from '../../components/Chip'
import { ConfidenceBar } from '../../components/ConfidenceBar'
import { Icon } from '../../components/Icon'
import type { Tone } from '../../lib/meta'

const RISK_TONE: Record<Risk['severity'], Tone> = { low: 'neutral', medium: 'amber', high: 'red' }

export function DecisionSupportCard({ support }: { support: DecisionSupport | null }) {
  return (
    <section className="card ai-card" aria-labelledby="ai-title">
      <header className="card-header">
        <h2 id="ai-title" className="card-title">
          <Icon name="sparkle" />
          AI decision support
        </h2>
        {support && (
          <span className="card-meta mono">
            {support.provider} · {support.model}
          </span>
        )}
      </header>

      {support ? (
        <div className="card-body ai-body">
          <div className="ai-verdict">
            <div className="ai-verdict-item">
              <span className="ai-label">Recommendation</span>
              <RecommendationChip recommendation={support.recommendation} />
            </div>
            <div className="ai-verdict-item ai-verdict-confidence">
              <span className="ai-label">Model confidence</span>
              <ConfidenceBar value={support.confidence} label="Model confidence" />
            </div>
          </div>

          <p className="ai-summary">{support.summary}</p>

          <div className="ai-columns">
            <div className="ai-block">
              <h3 className="ai-block-title">Name assessment</h3>
              <ul className="ai-checks">
                <AssessmentItem ok={support.name_assessment.english_name_ok} label="English name acceptable" />
                <AssessmentItem
                  ok={support.name_assessment.arabic_name_consistent}
                  label="Arabic name consistent with English"
                />
              </ul>
              {support.name_assessment.transliteration && (
                <p className="ai-translit">
                  <span className="muted">Transliteration</span>{' '}
                  <span className="mono">{support.name_assessment.transliteration}</span>
                </p>
              )}
              {support.name_assessment.notes && <p className="ai-notes">{support.name_assessment.notes}</p>}
            </div>

            <div className="ai-block">
              <h3 className="ai-block-title">Risks</h3>
              {support.risks.length === 0 ? (
                <p className="muted ai-none">No risks flagged.</p>
              ) : (
                <ul className="ai-risks">
                  {support.risks.map((risk) => (
                    <li key={risk.text}>
                      <Chip tone={RISK_TONE[risk.severity]} size="sm">
                        {risk.severity}
                      </Chip>
                      <span>{risk.text}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {support.questions_for_applicant.length > 0 && (
            <div className="ai-block">
              <h3 className="ai-block-title">Questions for the applicant</h3>
              <ol className="ai-questions">
                {support.questions_for_applicant.map((question) => (
                  <li key={question}>{question}</li>
                ))}
              </ol>
            </div>
          )}

          <p className="ai-advisory">
            <Icon name="shield" size={14} />
            Advisory only - registrar decides.
          </p>
        </div>
      ) : (
        <div className="card-body">
          <p className="muted">
            No assessment yet. Decision support is generated after the robot has entered and verified the application.
          </p>
        </div>
      )}
    </section>
  )
}

function AssessmentItem({ ok, label }: { ok: boolean; label: string }) {
  return (
    <li className={ok ? 'is-ok' : 'is-bad'}>
      <Icon name={ok ? 'checkCircle' : 'xCircle'} size={15} strokeWidth={2} />
      {label}
    </li>
  )
}
