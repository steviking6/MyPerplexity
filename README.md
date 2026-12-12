# MyPerplexity

Moteur de réponse conversationnel inspiré de Perplexity : un agent LangGraph décide quand chercher sur le web (Tavily), lit les résultats et rédige une réponse sourcée avec citations `[n]`, streamée en temps réel vers une interface React.

## Fonctionnalités

- **Agent LangGraph** : boucle modèle ⇄ outil de recherche, mémoire de conversation par `checkpoint_id`.
- **Streaming SSE** : progression de l'agent (recherche → lecture → rédaction) et texte de la réponse en direct.
- **Citations vérifiées** : les sources sont numérotées côté serveur ; un filtre de streaming supprime les citations qui ne correspondent à aucune source.
- **Guardrails** : validation de l'entrée, normalisation Unicode, résultats de recherche traités comme données non fiables (protection contre l'injection de prompt), filtrage par domaine.
- **Interruption propre** : un arrêt en cours de réponse est réparé dans l'historique, la question suivante n'est pas « polluée ».
- **Interface web** : thème clair/sombre, timeline de l'agent, cartes de sources, citations cliquables.

## Architecture

```
MyPerplexity/
├── Server/                      # API FastAPI + agent LangGraph
│   ├── app.py                   # graphe, endpoint SSE /chat_stream
│   ├── prompts/
│   │   ├── system_prompts.py    # prompt système versionné
│   │   └── guardrails.py        # validation, filtrage des sources, citations
│   ├── app.ipynb                # exploration initiale
│   └── requirements.txt
└── Client/                      # interface React + Vite (voir Client/README.md)
```

| Composant | Technologies |
|---|---|
| LLM | Google Gemini (`langchain-google-genai`) |
| Recherche web | Tavily (`langchain-tavily`) |
| Orchestration | LangGraph |
| API | FastAPI, Server-Sent Events |
| Client | React 19, Vite, react-markdown |

## Démarrage

### Prérequis

- Python 3.12+
- Node.js 20+
- Une clé API [Google AI Studio](https://aistudio.google.com/) et une clé [Tavily](https://tavily.com/)

### Serveur

```bash
cd Server
python -m venv venv
source venv/bin/activate          # Windows : venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # puis renseigner GOOGLE_API_KEY et TAVILY_API_KEY
python app.py                     # http://127.0.0.1:8000 (Swagger : /docs)
```

### Client

```bash
cd Client
npm install
npm run dev                       # http://localhost:5173
```

## API

`GET /chat_stream?message=...&checkpoint_id=...`

Renvoie un flux `text/event-stream`. Chaque événement est un objet JSON avec un champ `type` :

| Type | Contenu |
|---|---|
| `checkpoint` | `checkpoint_id` de la conversation (à renvoyer pour les questions de suivi) |
| `search_start` | `query` lancée par l'agent |
| `search_results` | `sources: [{id, title, url}]` |
| `content` | morceau de texte de la réponse |
| `guardrail` / `error` | `message` à afficher |
| `end` | fin du tour |

## Limites connues

- La mémoire des conversations est en RAM (`MemorySaver`) : elle est perdue au redémarrage du serveur.
- CORS ouvert (`*`) et pas de limitation de débit : configuration de développement.
- Le message transite dans l'URL (requête GET).
