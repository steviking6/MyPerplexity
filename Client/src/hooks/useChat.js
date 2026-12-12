import { useCallback, useRef, useState } from 'react'
import { streamChat } from '../api'

/**
 * Un tour = une question + la progression de l'agent + les sources + la réponse.
 * steps : [{ type: 'search', queries }, { type: 'read', sources }, { type: 'write' }, ...]
 * Les étapes consécutives de même type sont fusionnées (deux recherches d'affilée = une étape).
 */
function newTurn(question) {
  return {
    id: crypto.randomUUID(),
    question,
    steps: [],
    sources: [],
    answer: '',
    status: 'streaming', // streaming | done | stopped | error
    notice: null, // { kind: 'warning' | 'error', message }
  }
}

function pushStep(steps, type, payload = {}) {
  const last = steps.at(-1)
  if (last?.type === type) {
    const merged = { ...last }
    if (payload.queries) merged.queries = [...last.queries, ...payload.queries]
    if (payload.sources) merged.sources = [...last.sources, ...payload.sources]
    return [...steps.slice(0, -1), merged]
  }
  return [...steps, { type, ...payload }]
}

function applyEvent(turn, event) {
  switch (event.type) {
    case 'search_start':
      return { ...turn, steps: pushStep(turn.steps, 'search', { queries: [event.query] }) }
    case 'search_results':
      return {
        ...turn,
        sources: [...turn.sources, ...event.sources],
        steps: pushStep(turn.steps, 'read', { sources: event.sources }),
      }
    case 'content':
      return { ...turn, answer: turn.answer + event.content, steps: pushStep(turn.steps, 'write') }
    case 'guardrail':
      return { ...turn, notice: { kind: 'warning', message: event.message } }
    case 'error':
      return { ...turn, status: 'error', notice: { kind: 'error', message: event.message } }
    case 'end':
      return turn.status === 'streaming' ? { ...turn, status: 'done' } : turn
    default:
      return turn
  }
}

export function useChat() {
  const [turns, setTurns] = useState([])
  const [isStreaming, setIsStreaming] = useState(false)
  const checkpointRef = useRef(null)
  const abortRef = useRef(null)

  const updateTurn = useCallback((id, update) => {
    setTurns((all) => all.map((t) => (t.id === id ? update(t) : t)))
  }, [])

  const send = useCallback(
    async (question) => {
      const turn = newTurn(question)
      setTurns((all) => [...all, turn])
      setIsStreaming(true)

      const controller = new AbortController()
      abortRef.current = controller

      try {
        await streamChat({
          message: question,
          checkpointId: checkpointRef.current,
          signal: controller.signal,
          onEvent: (event) => {
            if (event.type === 'checkpoint') checkpointRef.current = event.checkpoint_id
            else updateTurn(turn.id, (t) => applyEvent(t, event))
          },
        })
        // Flux coupé sans événement `end`
        updateTurn(turn.id, (t) => (t.status === 'streaming' ? { ...t, status: 'done' } : t))
      } catch (err) {
        if (err.name === 'AbortError') {
          updateTurn(turn.id, (t) => ({ ...t, status: 'stopped' }))
        } else {
          updateTurn(turn.id, (t) => ({
            ...t,
            status: 'error',
            notice: { kind: 'error', message: 'Impossible de joindre le serveur. Est-il bien lancé ?' },
          }))
        }
      } finally {
        abortRef.current = null
        setIsStreaming(false)
      }
    },
    [updateTurn],
  )

  const stop = useCallback(() => abortRef.current?.abort(), [])

  const reset = useCallback(() => {
    abortRef.current?.abort()
    checkpointRef.current = null
    setTurns([])
  }, [])

  return { turns, isStreaming, send, stop, reset }
}
