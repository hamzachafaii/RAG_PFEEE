"""Chat endpoint: retrieval + source-grounded answer generation."""

from __future__ import annotations

import logging
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status

from ..config import settings
from ..deps import get_current_user, get_db
from ..rag.chat import generate_answer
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


def _citation_from_results(conn, results: list[RetrievedChunk]) -> Optional[dict]:
    """Create a citation row from the best retrieved chunk, when possible."""
    if not results:
        return None
    meta = results[0].metadata or {}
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


def _persist_exchange(
    conn,
    user_id: int,
    history_id: Optional[int],
    question: str,
    answer: str,
    results: list[RetrievedChunk],
) -> tuple[int, dict, dict]:
    """Save the human question and the AI answer in the conversation."""
    if history_id is None:
        title = question if len(question) <= 60 else f"{question[:57].rstrip()}…"
        history_id = conn.execute(
            "INSERT INTO history (titre, user_id) VALUES (%s, %s) RETURNING id",
            (title, user_id),
        ).fetchone()["id"]

    citation = _citation_from_results(conn, results)
    citation_id = citation["id"] if citation else None

    human = conn.execute(
        """
        INSERT INTO messages (id_history, message, sender)
        VALUES (%s, %s, 'human')
        RETURNING id, id_history, date_creation, message, sender, meta_data
        """,
        (history_id, question),
    ).fetchone()
    reply = conn.execute(
        """
        INSERT INTO messages (id_history, message, sender, meta_data)
        VALUES (%s, %s, 'ai', %s)
        RETURNING id, id_history, date_creation, message, sender, meta_data
        """,
        (history_id, answer, citation_id),
    ).fetchone()

    return (
        history_id,
        _message_payload(human, None),
        _message_payload(reply, citation),
    )



@router.post("/chat", response_model=ChatAnswerResponse)
def chat(
    payload: ChatRequest,
    user: dict = Depends(get_current_user),
    conn=Depends(get_db),
):
    """Retrieve the top chunks and generate a source-grounded answer.

    The LLM receives a system prompt telling it to use only the retrieved
    chunks, the numbered context, the recent conversation history and the
    question. Retrieved text and history are treated as untrusted data.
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
    try:
        result = get_retrieval_index().query_chunks(message, n_results=top_k)
    except Exception as exc:
        logger.exception("Retrieval failed for user %s", user.get("id"))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="La recherche documentaire est indisponible.",
        ) from exc

    ids = (result.get("ids") or [[]])[0] or []
    documents = (result.get("documents") or [[]])[0] or []
    metadatas = (result.get("metadatas") or [[]])[0] or []
    distances = (result.get("distances") or [[]])[0] or []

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

    if payload.history is not None:
        prompt_history = [turn.model_dump() for turn in payload.history]
    elif payload.history_id is not None:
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
        prompt_history = [
            {"sender": row["sender"], "message": row["message"]}
            for row in reversed(rows)
        ]
    else:
        prompt_history = []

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
        "chat user=%s top_k=%s results=%s answer_chars=%s duration=%.3fs",
        user.get("id"),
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
    )
