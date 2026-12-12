import { AgentProgress } from './AgentProgress'
import { Answer } from './Answer'
import { Sources } from './Sources'

export function Turn({ turn }) {
  const streaming = turn.status === 'streaming'

  return (
    <article className="turn">
      <h2 className="turn-question">{turn.question}</h2>

      <AgentProgress steps={turn.steps} status={turn.status} />
      <Sources sources={turn.sources} />

      {turn.answer && (
        <section>
          <h3 className="section-title">Réponse</h3>
          <Answer text={turn.answer} sources={turn.sources} streaming={streaming} />
        </section>
      )}

      {turn.notice && <div className={`notice notice-${turn.notice.kind}`}>{turn.notice.message}</div>}
      {turn.status === 'stopped' && <div className="notice">Génération interrompue.</div>}
    </article>
  )
}
