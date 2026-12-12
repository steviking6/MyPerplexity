import { MoonIcon, PlusIcon, SunIcon } from './icons'

export function Header({ theme, onToggleTheme, onNewChat, showNewChat }) {
  return (
    <header className="header">
      <span className="logo">
        <span className="logo-mark" />
        MyPerplexity
      </span>
      <div className="header-actions">
        {showNewChat && (
          <button className="button-ghost" onClick={onNewChat} aria-label="Nouvelle conversation">
            <PlusIcon />
            <span className="hide-mobile">Nouvelle conversation</span>
          </button>
        )}
        <button
          className="icon-button"
          onClick={onToggleTheme}
          aria-label={theme === 'dark' ? 'Passer en thème clair' : 'Passer en thème sombre'}
          title={theme === 'dark' ? 'Thème clair' : 'Thème sombre'}
        >
          {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
        </button>
      </div>
    </header>
  )
}
