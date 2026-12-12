import { useState } from 'react'
import { hostname } from '../utils'

const PREVIEW = 4

export function Sources({ sources }) {
  const [expanded, setExpanded] = useState(false)
  if (sources.length === 0) return null

  const shown = expanded ? sources : sources.slice(0, PREVIEW)
  const hidden = sources.length - PREVIEW

  return (
    <section className="sources">
      <h3 className="section-title">Sources</h3>
      <div className="source-grid">
        {shown.map((source) => (
          <a key={source.id} id={`source-${source.id}`} className="source-card" href={source.url} target="_blank" rel="noreferrer">
            <span className="source-title">{source.title}</span>
            <span className="source-meta">
              <span className="source-num">{source.id}</span>
              {hostname(source.url)}
            </span>
          </a>
        ))}
        {!expanded && hidden > 0 && (
          <button className="source-card source-more" onClick={() => setExpanded(true)}>
            +{hidden} source{hidden > 1 ? 's' : ''}
          </button>
        )}
      </div>
    </section>
  )
}
