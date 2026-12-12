import { useEffect, useRef } from 'react'
import { Composer } from './components/Composer'
import { Header } from './components/Header'
import { Turn } from './components/Turn'
import { useChat } from './hooks/useChat'
import { useTheme } from './hooks/useTheme'

const SUGGESTIONS = [
  'Quelle est la météo à Douala aujourd’hui ?',
  'Qui a gagné le dernier Ballon d’Or ?',
  'Quelles sont les dernières avancées en IA ?',
]

export default function App() {
  const { theme, toggle } = useTheme()
  const { turns, isStreaming, send, stop, reset } = useChat()
  const bottomRef = useRef(null)
  const lastTurn = turns.at(-1)

  // Suit la réponse en cours, sauf si l'utilisateur est remonté dans la conversation
  useEffect(() => {
    const nearBottom = window.innerHeight + window.scrollY >= document.body.scrollHeight - 200
    if (nearBottom) bottomRef.current?.scrollIntoView({ block: 'end' })
  }, [lastTurn])

  // Une nouvelle question remonte toujours en vue
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'end' })
  }, [turns.length])

  const empty = turns.length === 0

  return (
    <div className="app">
      <Header theme={theme} onToggleTheme={toggle} onNewChat={reset} showNewChat={!empty} />

      {empty ? (
        <main className="home">
          <h1 className="home-title">Que voulez-vous savoir ?</h1>
          <Composer onSend={send} onStop={stop} isStreaming={isStreaming} placeholder="Posez une question…" autoFocus />
          <div className="suggestions">
            {SUGGESTIONS.map((s) => (
              <button key={s} className="chip chip-button" onClick={() => send(s)}>
                {s}
              </button>
            ))}
          </div>
        </main>
      ) : (
        <>
          <main className="thread">
            {turns.map((turn) => (
              <Turn key={turn.id} turn={turn} />
            ))}
            <div ref={bottomRef} />
          </main>
          <div className="composer-dock">
            <Composer onSend={send} onStop={stop} isStreaming={isStreaming} placeholder="Posez une question de suivi…" autoFocus />
          </div>
        </>
      )}
    </div>
  )
}
