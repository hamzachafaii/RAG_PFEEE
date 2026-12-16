"""Chat endpoint: retrieval + source-grounded answer generation."""

from __future__ import annotations

import json
import logging
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from ..config import settings
from ..db import connection
from ..deps import get_current_user, get_db
from ..rag.chat import NO_CONTEXT_ANSWER, build_chat_messages, generate_answer
from ..rag.chat_graph import (
    chunks_from_query,
    get_chat_graph,
    get_chat_plan_graph,
)
from ..rag.llm import get_chat_llm
from ..rag.metadata import FILIERES
from ..rag.store import get_retrieval_index
from ..schemas import ChatAnswerResponse, ChatRequest, RetrievedChunk

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])


def _clean(value) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _meta(item) -> dict:
    if isinstance(item, dict):
        return item.get("metadata") or {}
    return getattr(item, "metadata", None) or {}


def _citation_from_results(
    conn, results: list, index: int = 0
) -> Optional[dict]:
    """Create a citation row from the selected chunk, when possible."""
    if not results:
        return None
    if not 0 <= index < len(results):
        index = 0
    meta = _meta(results[index])
    document1 = _clean(meta.get("title") or meta.get("document1") or meta.get("document"))
    if not document1:
        return None

    document_id = meta.get("document_id")
    try:
        document_id = int(document_id) if document_id is not None else None
    except (TypeError, ValueError):
        document_id = None
    if document_id is not None:
        exists = conn.execute(
            "SELECT id FROM documents WHERE id = %s", (document_id,)
        ).fetchone()
        if exists is None:
            document_id = None

    page = meta.get("page")
    try:
        page = int(page) if page is not None else None
    except (TypeError, ValueError):
        page = None

    filiere = _clean(meta.get("filiere"))
    if filiere not in FILIERES:
        filiere = None

    return conn.execute(
        """
        INSERT INTO citation (document_id, document1, filiere, encadrant, page)
        VALUES (%s, %s, %s::filiere_enum, %s, %s)
        RETURNING id, document_id, document1, filiere, encadrant, page
        """,
        (document_id, document1, filiere, _clean(meta.get("encadrant")), page),
    ).fetchone()


def _message_payload(row: dict, citation: Optional[dict]) -> dict:
    return {
        "id": row["id"],
        "id_history": row["id_history"],
        "date_creation": row["date_creation"],
        "message": row["message"],
        "sender": row["sender"],
        "meta_data": row.get("meta_data"),
        "citation": citation,
    }


def _create_history(conn, user_id: int, question: str) -> int:
    title = question if len(question) <= 60 else f"{question[:57].rstrip()}…"
    return conn.execute(
        "INSERT INTO history (titre, user_id) VALUES (%s, %s) RETURNING id",
        (title, user_id),
    ).fetchone()["id"]


def _insert_human(conn, history_id: int, question: str) -> dict:
    return conn.execute(
        """
        INSERT INTO messages (id_history, message, sender)
        VALUES (%s, %s, 'human')
        RETURNING id, id_history, date_creation, message, sender, meta_data
        """,
        (history_id, question),
    ).fetchone()


def _insert_ai(
    conn, history_id: int, answer: str, citation_id: Optional[int]
) -> dict:
    return conn.execute(
        """
        INSERT INTO messages (id_history, message, sender, meta_data)
        VALUES (%s, %s, 'ai', %s)
        RETURNING id, id_history, date_creation, message, sender, meta_data
        """,
        (history_id, answer, citation_id),
    ).fetchone()


def _persist_exchange(
    conn,
    user_id: int,
    history_id: Optional[int],
    question: str,
    answer: str,
    results: list,
    citation_index: int = 0,
) -> tuple[int, dict, dict]:
    """Save the human question and the AI answer in the conversation."""
    if history_id is None:
        history_id = _create_history(conn, user_id, question)

    citation = _citation_from_results(conn, results, citation_index)
    citation_id = citation["id"] if citation else None

    human = _insert_human(conn, history_id, question)
    reply = _insert_ai(conn, history_id, answer, citation_id)

    return (
        history_id,
        _message_payload(human, None),
        _message_payload(reply, citation),
    )


def _prompt_history(payload: ChatRequest, conn, user: dict) -> list[dict]:
    """Load the recent turns used by rewriting and generation."""
    if payload.history is not None:
        return [turn.model_dump() for turn in payload.history]
    if payload.history_id is not None:
        rows = conn.execute(
            """
            SELECT m.sender, m.message
            FROM messages m
            JOIN history h ON h.id = m.id_history
            WHERE m.id_history = %s AND h.user_id = %s
            ORDER BY m.date_creation DESC, m.id DESC
            LIMIT 10
            """,
            (payload.history_id, user["id"]),
        ).fetchall()
        return [
            {"sender": row["sender"], "message": row["message"]}
            for row in reversed(rows)
        ]
    return []



def _results_from_query(raw: dict) -> list[RetrievedChunk]:
    """Convert the store's Chroma-shaped result to API chunks."""
    ids = (raw.get("ids") or [[]])[0] or []
    documents = (raw.get("documents") or [[]])[0] or []
    metadatas = (raw.get("metadatas") or [[]])[0] or []
    distances = (raw.get("distances") or [[]])[0] or []

    results: list[RetrievedChunk] = []
    for index, chunk_id in enumerate(ids):
        distance = distances[index] if index < len(distances) else None
        results.append(
            RetrievedChunk(
                id=str(chunk_id),
                text=documents[index] if index < len(documents) else "",
                metadata=metadatas[index] if index < len(metadatas) else {},
                distance=distance,
                score=(1.0 - distance)
                if isinstance(distance, (int, float))
                else None,
            )
        )
    return results


@router.post("/chat", response_model=ChatAnswerResponse)
def chat(
    payload: ChatRequest,
    user: dict = Depends(get_current_user),
    conn=Depends(get_db),
):
    """Answer a question with retrieval and optional decision-model steps.

    With ``mode != "baseline"`` the request goes through the decision graph
    (Jev routing/grading + query rewrite). ``mode="baseline"`` keeps the
    single-shot pipeline so both can be compared on the same question.
    """
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Le message est vide.")

    if payload.history_id is not None:
        owned = conn.execute(
            "SELECT id FROM history WHERE id = %s AND user_id = %s",
            (payload.history_id, user["id"]),
        ).fetchone()
        if owned is None:
            raise HTTPException(status_code=404, detail="Discussion introuvable.")

    top_k = max(1, min(int(payload.top_k or 6), 10))
    started = time.perf_counter()

    # History is loaded before retrieval now: the rewrite step needs it.
    prompt_history = _prompt_history(payload, conn, user)

    route = None
    standalone_query = None
    sufficient = None
    citation_index = 0
    state = None

    if payload.mode != "baseline":
        try:
            state = get_chat_graph().invoke(
                {
                    "question": message,
                    "history": prompt_history,
                    "top_k": top_k,
                }
            )
        except Exception:  # pragma: no cover - defensive
            logger.exception(
                "Decision graph failed for user %s; using the baseline path",
                user.get("id"),
            )
            state = None

    if state is not None:
        results = state.get("relevant") or []
        answer = (state.get("answer") or "").strip()
        route = state.get("route")
        standalone_query = state.get("standalone_query")
        sufficient = state.get("sufficient")
        citation_index = state.get("citation_index") or 0
        if not answer and not results:
            answer = NO_CONTEXT_ANSWER
    else:
        try:
            result = get_retrieval_index().query_chunks(
                message, n_results=top_k
            )
        except Exception as exc:
            logger.exception("Retrieval failed for user %s", user.get("id"))
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="La recherche documentaire est indisponible.",
            ) from exc

        results = _results_from_query(result)
        answer = generate_answer(
            get_chat_llm(),
            message,
            results,
            prompt_history,
        )

    if not answer:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="La génération de réponse a échoué. Réessayez.",
        )

    logger.info(
        "chat user=%s mode=%s route=%s rewritten=%r top_k=%s results=%s "
        "answer_chars=%s duration=%.3fs",
        user.get("id"),
        payload.mode,
        route,
        standalone_query,
        top_k,
        len(results),
        len(answer),
        time.perf_counter() - started,
    )

    history_id, user_message, answer_message = _persist_exchange(
        conn,
        user["id"],
        payload.history_id,
        message,
        answer,
        results,
        citation_index,
    )

    return ChatAnswerResponse(
        message=message,
        answer=answer,
        top_k=top_k,
        results=results,
        history_id=history_id,
        model=settings.llm_model,
        user_message=user_message,
        answer_message=answer_message,
        route=route,
        standalone_query=standalone_query,
        sufficient=sufficient,
    )


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


@router.post("/chat/stream")
def chat_stream(
    payload: ChatRequest,
    user: dict = Depends(get_current_user),
    conn=Depends(get_db),
):
    """Stream a chat answer over Server-Sent Events.

    Events: ``status`` (stage), ``start`` (history/user message), ``meta``
    (route/sufficiency), ``token`` (delta), ``done`` (saved message) and
    ``error``. The human message is saved before generation; if the stream dies,
    an interruption AI message preserves the human → ai alternation.
    """
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Le message est vide.")

    if payload.history_id is not None:
        owned = conn.execute(
            "SELECT id FROM history WHERE id = %s AND user_id = %s",
            (payload.history_id, user["id"]),
        ).fetchone()
        if owned is None:
            raise HTTPException(status_code=404, detail="Discussion introuvable.")

    top_k = max(1, min(int(payload.top_k or 6), 10))
    prompt_history = _prompt_history(payload, conn, user)
    plan_graph = get_chat_plan_graph()
    llm = get_chat_llm()

    def events():
        started = time.perf_counter()
        history_id = payload.history_id
        human_payload = None
        answer = ""
        reply_saved = False

        try:
            with connection(settings) as db:
                yield _sse({"type": "status", "stage": "retrieving"})

                if history_id is None:
                    history_id = _create_history(db, user["id"], message)
                human_row = _insert_human(db, history_id, message)
                db.commit()
                human_payload = _message_payload(human_row, None)
                yield _sse(
                    {
                        "type": "start",
                        "history_id": history_id,
                        "user_message": human_payload,
                        "model": settings.llm_model,
                    }
                )

                route = None
                standalone_query = None
                sufficient = None
                citation_index = 0

                if payload.mode == "baseline":
                    raw = get_retrieval_index().query_chunks(
                        message, n_results=top_k
                    )
                    results = chunks_from_query(raw)
                    sufficient = bool(results)
                    planned = ""
                else:
                    state = plan_graph.invoke(
                        {
                            "question": message,
                            "history": prompt_history,
                            "top_k": top_k,
                        }
                    )
                    results = state.get("relevant") or []
                    route = state.get("route")
                    standalone_query = state.get("standalone_query")
                    sufficient = state.get("sufficient")
                    citation_index = state.get("citation_index") or 0
                    planned = (state.get("answer") or "").strip()

                yield _sse(
                    {
                        "type": "meta",
                        "route": route,
                        "standalone_query": standalone_query,
                        "sufficient": sufficient,
                    }
                )

                if planned:
                    answer = planned
                    yield _sse({"type": "token", "delta": planned})
                else:
                    yield _sse({"type": "status", "stage": "generating"})
                    messages = build_chat_messages(
                        message, results, prompt_history
                    )
                    stream_method = getattr(llm, "stream", None)
                    if callable(stream_method):
                        for delta in stream_method(messages):
                            if delta:
                                answer += delta
                                yield _sse({"type": "token", "delta": delta})
                    else:
                        answer = generate_answer(
                            llm, message, results, prompt_history
                        )
                        if answer:
                            yield _sse({"type": "token", "delta": answer})
                    if not answer.strip():
                        raise RuntimeError("empty answer")

                citation = _citation_from_results(db, results, citation_index)
                citation_id = citation["id"] if citation else None
                reply_row = _insert_ai(db, history_id, answer, citation_id)
                db.commit()
                reply_saved = True

                logger.info(
                    "chat/stream user=%s mode=%s route=%s results=%s "
                    "answer_chars=%s duration=%.3fs",
                    user.get("id"),
                    payload.mode,
                    route,
                    len(results),
                    len(answer),
                    time.perf_counter() - started,
                )

                yield _sse(
                    {
                        "type": "done",
                        "history_id": history_id,
                        "answer": answer,
                        "answer_message": _message_payload(reply_row, citation),
                        "user_message": human_payload,
                        "results": results,
                        "route": route,
                        "standalone_query": standalone_query,
                        "sufficient": sufficient,
                        "model": settings.llm_model,
                    }
                )
        except Exception:  # pragma: no cover - network dependent
            logger.exception("chat/stream failed for user %s", user.get("id"))
            if (
                not reply_saved
                and history_id is not None
                and human_payload is not None
            ):
                try:
                    with connection(settings) as db:
                        text = (
                            (answer or "").strip()
                            or "La génération a été interrompue."
                        )
                        row = _insert_ai(db, history_id, text, None)
                        db.commit()
                        reply_saved = True
                    yield _sse(
                        {
                            "type": "error",
                            "message": "La génération a été interrompue. Réessayez.",
                            "history_id": history_id,
                            "answer_message": _message_payload(row, None),
                        }
                    )
                    return
                except Exception:
                    logger.exception("Could not save the interrupted answer")
            yield _sse(
                {
                    "type": "error",
                    "message": "La génération a échoué. Réessayez.",
                }
            )
        finally:
            # Client disconnected mid-stream: keep human → ai alternation valid.
            if not reply_saved and history_id is not None and human_payload is not None:
                try:
                    with connection(settings) as db:
                        text = (
                            (answer or "").strip()
                            or "La génération a été interrompue."
                        )
                        _insert_ai(db, history_id, text, None)
                        db.commit()
                except Exception:
                    logger.exception("Could not save the interrupted answer")

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
