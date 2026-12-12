import { useCallback, useState } from 'react'

// Le thème initial est posé par le script inline d'index.html (localStorage ou préférence système)
export function useTheme() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || 'light')

  const toggle = useCallback(() => {
    setTheme((current) => {
      const next = current === 'dark' ? 'light' : 'dark'
      document.documentElement.dataset.theme = next
      localStorage.setItem('theme', next)
      return next
    })
  }, [])

  return { theme, toggle }
}
