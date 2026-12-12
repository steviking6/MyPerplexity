import json
import logging
import os
from typing import Annotated, Literal, TypedDict
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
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

llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash")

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
    system = SystemMessage(content=build_agent_system_prompt())
    result = await llm_with_tools.ainvoke([system, *state["messages"]])
    return {"messages": [result]}


def tools_router(state: State) -> Literal["tool_node", "__end__"]:
    last_message = state["messages"][-1]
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

    if is_new:
        yield sse({"type": "checkpoint", "checkpoint_id": thread_id})

    try:
        events = graph.astream_events(
            {"messages": [HumanMessage(content=message)]},
            config=config,
            version="v2",
        )

        async for event in events:
            kind = event["event"]

            if kind == "on_chat_model_stream":
                if event["metadata"].get("langgraph_node") != "model":
                    continue
                text = citations.feed(event["data"]["chunk"].text)
                if text:
                    yield sse({"type": "content", "content": text})

            elif kind == "on_chat_model_end":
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

    except Exception:
        # Le détail part dans les logs, pas chez le client
        logger.exception("Chat stream failed (thread_id=%s)", thread_id)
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
