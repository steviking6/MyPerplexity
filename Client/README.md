# MyPerplexity — Client

Interface web (React + Vite) de MyPerplexity : chat avec recherche web, progression de l'agent en direct, sources et citations cliquables, thème clair/sombre.

## Lancer

```bash
npm install
npm run dev        # http://localhost:5173
```

Le serveur FastAPI doit tourner (`python app.py` dans `Server/`, port 8000).
Pour pointer vers une autre URL, copier `.env.example` en `.env` et modifier `VITE_API_URL`.

## Structure

```
src/
├── api.js                    # appel SSE à /chat_stream (fetch + ReadableStream)
├── hooks/
│   ├── useChat.js            # état de la conversation, événements SSE -> tours
│   └── useTheme.js           # thème clair/sombre (localStorage + préférence système)
├── components/
│   ├── AgentProgress.jsx     # timeline : recherche -> lecture -> rédaction
│   ├── Sources.jsx           # cartes des sources
│   ├── Answer.jsx            # réponse Markdown, [n] -> pastilles de citation
│   ├── Composer.jsx          # zone de saisie (Entrée / Maj+Entrée, Stop)
│   ├── Header.jsx
│   └── icons.jsx
└── utils.js
```

## Événements SSE consommés

| Type | Contenu | Rendu |
|---|---|---|
| `checkpoint` | `checkpoint_id` | conservé pour les questions de suivi |
| `search_start` | `query` | étape « Recherche sur le web » |
| `search_results` | `sources: [{id, title, url}]` | étape « Lecture des sources » + cartes |
| `content` | morceau de texte | étape « Rédaction » + réponse |
| `guardrail` / `error` | `message` | bandeau d'avertissement / d'erreur |
| `end` | — | fin du tour |
