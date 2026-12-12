import { memo, useMemo } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { hostname, linkCitations } from '../utils'

function Citation({ id, source }) {
  // Citation sans source connue : le serveur les filtre déjà, on reste défensif
  if (!source) return null
  return (
    <a className="citation" href={source.url} target="_blank" rel="noreferrer" title={`${source.title}\n${hostname(source.url)}`}>
      {id}
    </a>
  )
}

export const Answer = memo(function Answer({ text, sources, streaming }) {
  const byId = useMemo(() => new Map(sources.map((s) => [String(s.id), s])), [sources])

  const components = useMemo(
    () => ({
      a({ href = '', children }) {
        if (href.startsWith('#cite-')) {
          const ids = href.slice('#cite-'.length).split(',')
          return (
            <span className="citation-group">
              {ids.map((id) => (
                <Citation key={id} id={id} source={byId.get(id)} />
              ))}
            </span>
          )
        }
        return (
          <a href={href} target="_blank" rel="noreferrer">
            {children}
          </a>
        )
      },
    }),
    [byId],
  )

  return (
    <div className={`answer markdown ${streaming ? 'answer-streaming' : ''}`}>
      <Markdown remarkPlugins={[remarkGfm]} components={components}>
        {linkCitations(text)}
      </Markdown>
    </div>
  )
})
