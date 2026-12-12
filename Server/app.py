import asyncio
import json
import logging
import os
from collections import defaultdict
from contextlib import aclosing
from typing import Annotated, Literal, TypedDict
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_tavily import TavilySearch
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph, add_messages

from prompts import (
    PROMPT_VERSION,
    CitationStreamFilter,
    GuardrailViolation,
    build_agent_system_prompt,
    check_user_input,
    filter_search_results,
    format_search_results,
)

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("myperplexity")

if not (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")):
    raise ValueError("Set GOOGLE_API_KEY or GEMINI_API_KEY in your environment or .env file")

# --- LLM + outils -----------------------------------------------------------

LLM_MODEL = "gemini-3.5-flash"
LLM_PROVIDER = "Google"

llm = ChatGoogleGenerativeAI(model=LLM_MODEL)

search_tool = TavilySearch(max_results=5)
tools = [search_tool]
tools_by_name = {t.name: t for t in tools}

llm_with_tools = llm.bind_tools(tools=tools)

memory = MemorySaver()


# --- Graphe ------------------------------------------------------------------

class State(TypedDict):
    messages: Annotated[list, add_messages]


async def model_node(state: State):
    # Injecté à chaque appel plutôt que stocké dans l'état : la date reste à jour
    # et le prompt n'est pas dupliqué dans l'historique à chaque tour.
    system = SystemMessage(content=build_agent_system_prompt(model_name=LLM_MODEL, model_provider=LLM_PROVIDER))
    result = await llm_with_tools.ainvoke([system, *state["messages"]])
    return {"messages": [result]}


def tools_router(state: State) -> Literal["tool_node", "__end__"]:
    # Historique vide possible après le retrait d'un tour interrompu (voir close_interrupted_turn)
    last_message = state["messages"][-1] if state["messages"] else None
    if getattr(last_message, "tool_calls", None):
        return "tool_node"
    return END


def sources_in_current_turn(messages: list) -> int:
    """Nombre de sources déjà citables depuis le dernier message utilisateur."""
    count = 0
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        if isinstance(message, ToolMessage) and message.artifact:
            count += len(message.artifact.get("sources", []))
    return count


async def tool_node(state: State):
    tool_messages = []
    next_id = sources_in_current_turn(state["messages"]) + 1

    for tool_call in state["messages"][-1].tool_calls:
        tool = tools_by_name.get(tool_call["name"])
        if tool is None:
            # Chaque tool_call doit recevoir un ToolMessage, sinon le prochain appel au LLM échoue
            content, artifact = f"Error: unknown tool '{tool_call['name']}'", None
        else:
            output = await tool.ainvoke(tool_call["args"])
            results = output.get("results", []) if isinstance(output, dict) else []
            if not results:
                # Sinon une recherche vide/en erreur est invisible (ex. arguments ajoutés par le modèle)
                logger.warning("Search returned no results. args=%s output=%.300s", tool_call["args"], output)
            sources = filter_search_results(results, start_id=next_id)
            next_id += len(sources)
            content = format_search_results(sources)
            # L'artifact n'est pas envoyé au LLM mais reste dans l'état : c'est lui qu'on streame au client
            artifact = {"sources": [{k: s[k] for k in ("id", "title", "url")} for s in sources]}

        tool_messages.append(
            ToolMessage(
                content=content,
                artifact=artifact,
                tool_call_id=tool_call["id"],
                name=tool_call["name"],
            )
        )

    return {"messages": tool_messages}


graph_builder = StateGraph(State)

graph_builder.add_node("model", model_node)
graph_builder.add_node("tool_node", tool_node)
graph_builder.set_entry_point("model")

graph_builder.add_conditional_edges(
    "model",
    tools_router,
    {"tool_node": "tool_node", END: END},
)
graph_builder.add_edge("tool_node", "model")

graph = graph_builder.compile(checkpointer=memory)


# --- API -----------------------------------------------------------------------

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # à restreindre à l'origine du client en prod
    allow_methods=["GET"],
    allow_headers=["*"],
)


def sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


# Une seule exécution à la fois par conversation : sans ça, une question envoyée juste après
# un Stop lit l'historique avant que le tour interrompu soit refermé, et les deux exécutions
# écrivent dans le même thread. (Un verrou par thread_id, en mémoire comme MemorySaver.)
thread_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


# Réponse partielle des tours coupés par le client, en attente de réparation (voir generate_chat_events)
interrupted_partials: dict[str, str] = {}


INTERRUPTED_MARKER = "[The user stopped this answer. Do not resume it unless they ask.]"


async def close_interrupted_turn(config: dict, partial_answer: str = "") -> None:
    """
    Referme un tour coupé (Stop côté client, erreur) pour garder un historique valide.
    Sans effet si le dernier tour s'est terminé normalement.
    Sans ça, la question interrompue reste sans réponse et le modèle y répond au tour suivant ;
    et un appel d'outil sans ToolMessage fait échouer le prochain appel à Gemini.
    """
    state = await graph.aget_state(config)
    messages = state.values.get("messages", [])
    last = messages[-1] if messages else None
    if last is None or (isinstance(last, AIMessage) and not last.tool_calls):
        return  # le tour s'est terminé normalement

    # Tour coupé avant tout texte de réponse : on le retire de l'historique du modèle.
    # Testé : avec juste un marqueur "interrompu", Gemini répond quand même à l'ancienne question.
    turn_start = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
    turn = messages[turn_start:]
    if not partial_answer and not any(isinstance(m, AIMessage) and m.text for m in turn):
        await graph.aupdate_state(config, {"messages": [RemoveMessage(id=m.id) for m in turn]}, as_node="model")
        return

    patch = []
    if isinstance(last, AIMessage):
        patch += [
            ToolMessage(content="Cancelled: the turn was interrupted.", tool_call_id=tc["id"], name=tc["name"])
            for tc in last.tool_calls
        ]
    patch.append(AIMessage(content=f"{partial_answer}\n\n{INTERRUPTED_MARKER}".strip()))
    # as_node="model" : le routeur voit un AIMessage sans tool_calls, le graphe est donc terminé
    await graph.aupdate_state(config, {"messages": patch}, as_node="model")


async def generate_chat_events(message: str, checkpoint_id: str | None):
    """
    Événements SSE émis (un JSON par ligne `data:`) :
      checkpoint     -> {"checkpoint_id"}     id du thread, uniquement pour une nouvelle conversation
      content        -> {"content"}           morceau de la réponse
      search_start   -> {"query"}             le modèle lance une recherche
      search_results -> {"sources": [{id, title, url}]}  id = numéro [n] cité dans le texte
      guardrail      -> {"code", "message"}  message refusé avant d'atteindre le modèle
      error          -> {"message"}
      end            -> fin du flux
    """
    try:
        message = check_user_input(message)
    except GuardrailViolation as violation:
        yield sse({"type": "guardrail", "code": violation.code, "message": violation.user_message})
        yield sse({"type": "end"})
        return

    is_new = checkpoint_id is None
    thread_id = checkpoint_id or str(uuid4())
    config = {
        "configurable": {"thread_id": thread_id},
        "metadata": {"prompt_version": PROMPT_VERSION},  # visible dans les traces LangSmith
    }
    citations = CitationStreamFilter()
    partial_answer = ""  # texte de l'appel au modèle en cours, pas encore sauvegardé dans l'état

    if is_new:
        yield sse({"type": "checkpoint", "checkpoint_id": thread_id})

    async with thread_locks[thread_id]:
        # Répare un éventuel tour précédent coupé par le client. Ça ne peut pas se faire au moment
        # de la coupure : Starlette annule via anyio, et dans un scope annulé chaque `await` relève
        # CancelledError (asyncio.shield compris) -> le nettoyage partirait après la requête suivante.
        await close_interrupted_turn(config, interrupted_partials.pop(thread_id, ""))
        try:
            # aclosing : ferme explicitement le flux d'événements (et l'exécution du graphe) en sortant
            # du bloc, y compris quand le client coupe pendant un `yield`.
            async with aclosing(
                graph.astream_events(
                    {"messages": [HumanMessage(content=message)]},
                    config=config,
                    version="v2",
                    # Checkpoints écrits avant l'étape suivante : en mode "async" (défaut), l'écriture d'un run
                    # annulé peut arriver après close_interrupted_turn et réécraser l'historique nettoyé.
                    durability="sync",
                )
            ) as events:
                async for event in events:
                    kind = event["event"]

                    if kind == "on_chat_model_stream":
                        if event["metadata"].get("langgraph_node") != "model":
                            continue
                        text = citations.feed(event["data"]["chunk"].text)
                        if text:
                            partial_answer += text
                            yield sse({"type": "content", "content": text})

                    elif kind == "on_chat_model_end":
                        partial_answer = ""
                        for tool_call in getattr(event["data"]["output"], "tool_calls", None) or []:
                            if tool_call["name"] == search_tool.name:
                                yield sse({"type": "search_start", "query": tool_call["args"].get("query", "")})

                    elif kind == "on_chain_end" and event["name"] == "tool_node":
                        sources = [
                            source
                            for message in event["data"]["output"]["messages"]
                            if message.artifact
                            for source in message.artifact.get("sources", [])
                        ]
                        citations.add_sources(sources)
                        yield sse({"type": "search_results", "sources": sources})

            if rest := citations.flush():
                yield sse({"type": "content", "content": rest})

        except (asyncio.CancelledError, GeneratorExit):
            # Le client a coupé le flux (bouton Stop, onglet fermé)
            # Aucun `await` possible ici (scope annulé) : on note la réponse partielle, la réparation
            # de l'historique se fera au début de la prochaine requête sur ce thread.
            logger.info("Client disconnected (thread_id=%s)", thread_id)
            interrupted_partials[thread_id] = partial_answer
            raise

        except Exception:
            # Le détail part dans les logs, pas chez le client
            logger.exception("Chat stream failed (thread_id=%s)", thread_id)
            await close_interrupted_turn(config, partial_answer)
            yield sse({"type": "error", "message": "Une erreur est survenue. Merci de réessayer."})

    yield sse({"type": "end"})


@app.get("/chat_stream")
async def chat_stream(
    message: str = Query(..., min_length=1, max_length=20_000),  # garde-fou HTTP ; la vraie limite est dans check_user_input
    checkpoint_id: str | None = None,
):
    # GET pour rester compatible avec EventSource côté navigateur
    return StreamingResponse(
        generate_chat_events(message, checkpoint_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
