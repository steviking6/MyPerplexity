import { useEffect, useRef, useState } from 'react'
import { ArrowUpIcon, StopIcon } from './icons'

const MAX_CHARS = 4000 // aligné sur GuardrailConfig.max_input_chars côté serveur

export function Composer({ onSend, onStop, isStreaming, placeholder, autoFocus }) {
  const [value, setValue] = useState('')
  const textareaRef = useRef(null)

  // Hauteur auto, plafonnée par le CSS (max-height)
  useEffect(() => {
    const el = textareaRef.current
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [value])

  const canSend = value.trim().length > 0 && !isStreaming

  function submit(e) {
    e?.preventDefault()
    if (!canSend) return
    onSend(value.trim())
    setValue('')
  }

  function onKeyDown(e) {
    // Entrée envoie, Maj+Entrée va à la ligne ; on ignore Entrée pendant une composition IME
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e)
  }

  return (
    <form className="composer" onSubmit={submit}>
      <textarea
        ref={textareaRef}
        rows={1}
        value={value}
        maxLength={MAX_CHARS}
        placeholder={placeholder}
        autoFocus={autoFocus}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={onKeyDown}
      />
      {isStreaming ? (
        <button type="button" className="icon-button composer-button" onClick={onStop} aria-label="Arrêter">
          <StopIcon />
        </button>
      ) : (
        <button type="submit" className="icon-button composer-button" disabled={!canSend} aria-label="Envoyer">
          <ArrowUpIcon />
        </button>
      )}
    </form>
  )
}
