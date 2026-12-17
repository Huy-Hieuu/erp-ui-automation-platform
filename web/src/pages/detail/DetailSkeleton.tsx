/** Placeholder with the same blocks as the loaded page, so nothing jumps when data arrives. */
export function DetailSkeleton() {
  return (
    <div className="detail-skeleton" role="status" aria-busy="true">
      <span className="visually-hidden">Loading application</span>
      <header className="detail-header" aria-hidden="true">
        <div className="detail-heading">
          <span className="skeleton sk-title" />
          <span className="skeleton sk-arabic" />
          <span className="skeleton sk-meta" />
        </div>
        <div className="detail-badges">
          <span className="skeleton sk-chip" />
          <span className="skeleton sk-chip is-wide" />
        </div>
      </header>

      <div className="card lifecycle" aria-hidden="true">
        <ol className="lifecycle-steps">
          {Array.from({ length: 5 }, (_, index) => (
            <li key={index} className="lifecycle-step" data-state="pending">
              <span className="lifecycle-node" />
              <span className="lifecycle-text">
                <span className="skeleton sk-line" style={{ width: `${62 + ((index * 17) % 30)}%` }} />
                <span className="skeleton sk-line is-short" />
              </span>
            </li>
          ))}
        </ol>
      </div>

      <div className="detail-grid" aria-hidden="true">
        <div className="detail-main">
          {[4, 6, 5].map((rows, card) => (
            <div key={card} className="card">
              <div className="card-header">
                <span className="skeleton sk-heading" />
              </div>
              <div className="card-body sk-body">
                {Array.from({ length: rows }, (_, row) => (
                  <span key={row} className="skeleton sk-line" style={{ width: `${48 + ((row * 23 + card * 11) % 44)}%` }} />
                ))}
              </div>
            </div>
          ))}
        </div>
        <div className="detail-aside">
          <div className="detail-sticky">
            <div className="card">
              <div className="card-header">
                <span className="skeleton sk-heading" />
              </div>
              <div className="card-body sk-body">
                <span className="skeleton sk-line" />
                <span className="skeleton sk-textarea" />
                <div className="decision-actions">
                  <span className="skeleton sk-button" />
                  <span className="skeleton sk-button" />
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
