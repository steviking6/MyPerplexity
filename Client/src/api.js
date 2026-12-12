const API_URL = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000'

/**
 * Appelle /chat_stream et transmet chaque événement SSE à `onEvent`.
 *
 * On utilise fetch + ReadableStream plutôt qu'EventSource : EventSource se reconnecte
 * automatiquement quand le serveur ferme le flux (donc renverrait la question),
 * et ne peut pas être annulé proprement avec un AbortController.
 */
export async function streamChat({ message, checkpointId, signal, onEvent }) {
  const url = new URL('/chat_stream', API_URL)
  url.searchParams.set('message', message)
  if (checkpointId) url.searchParams.set('checkpoint_id', checkpointId)

  const response = await fetch(url, { signal, headers: { Accept: 'text/event-stream' } })
  if (!response.ok) throw new Error(`HTTP ${response.status}`)

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''

  while (true) {
    const { value, done } = await reader.read()
    if (done) break

    buffer += value
    // Un événement SSE se termine par une ligne vide ; le dernier morceau peut être incomplet
    const events = buffer.split('\n\n')
    buffer = events.pop()

    for (const raw of events) {
      const data = raw
        .split('\n')
        .filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5).trimStart())
        .join('\n')
      if (data) onEvent(JSON.parse(data))
    }
  }
}
