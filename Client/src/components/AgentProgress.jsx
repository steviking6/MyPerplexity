import { useState } from 'react'
import { ChevronIcon, SearchIcon } from './icons'

const LABELS = {
  think: 'Réflexion',
  search: 'Recherche sur le web',
  read: 'Lecture des sources',
  write: 'Rédaction de la réponse',
}

function StepBody({ step }) {
  if (step.type === 'search') {
    return (
      <div className="chips">
        {step.queries.map((query, i) => (
          <span key={i} className="chip" title={query}>
            <SearchIcon width={13} height={13} />
            {query}
          </span>
        ))}
      </div>
    )
  }
  if (step.type === 'read') {
    if (step.sources.length === 0) return <p className="step-empty">Aucun résultat exploitable</p>
    return (
      <div className="chips">
        {step.sources.map((source) => (
          <a key={source.id} className="chip chip-link" href={source.url} target="_blank" rel="noreferrer" title={source.title}>
            {source.url.replace(/^https?:\/\/(www\.)?/, '')}
          </a>
        ))}
      </div>
    )
  }
  return null
}

export function AgentProgress({ steps, status }) {
  const streaming = status === 'streaming'
  // Toujours déplié pendant le travail de l'agent, replié ensuite sauf si l'utilisateur le rouvre
  const [expandedAfter, setExpandedAfter] = useState(false)
  const open = streaming || expandedAfter

  const visible = steps.length > 0 ? steps : streaming ? [{ type: 'think' }] : []
  if (visible.length === 0) return null

  const searches = steps.filter((s) => s.type === 'search').reduce((n, s) => n + s.queries.length, 0)
  const summary = searches > 0 ? `${searches} recherche${searches > 1 ? 's' : ''}` : 'Réponse directe'

  return (
    <section className="progress">
      {!streaming && (
        <button className="progress-toggle" onClick={() => setExpandedAfter((o) => !o)} aria-expanded={open}>
          <span>{summary}</span>
          <ChevronIcon className={open ? 'rotated' : ''} />
        </button>
      )}

      {open && (
        <ol className="timeline">
          {visible.map((step, i) => {
            const active = streaming && i === visible.length - 1
            return (
              <li key={i} className={`step ${active ? 'step-active' : ''}`}>
                <span className="step-dot" />
                <div className="step-content">
                  <span className="step-label">{LABELS[step.type]}</span>
                  <StepBody step={step} />
                </div>
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
