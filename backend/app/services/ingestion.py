"""Run the LangGraph ingestion and keep PostgreSQL/vector rows in sync."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from langchain_core.runnables import RunnableLambda

from ..config import Settings, settings
from ..db import connection, get_document, set_status, update_document
from ..rag.decision import JevDecisionClient
from ..rag.graph import METADATA_SCHEMA, build_graph
from ..rag.llm import get_langchain_chat_model
from ..rag.metadata import FILIERES, finalize, merge_existing
from ..rag.store import PgVectorIndex, get_retrieval_index
from .documents import IngestionError, resolve_document_pdf

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_components: Optional[tuple[Any, PgVectorIndex]] = None


@dataclass
class IngestResult:
    document_id: Optional[int]
    status: str
    name: str = ""
    chunks: int = 0
    detail: dict = field(default_factory=dict)
    error: Optional[str] = None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _metadata_chain(cfg: Settings):
    """Build the JSON-mode chain, degrading to ``{}`` on any failure.

    DeepSeek rejects OpenAI's ``json_schema`` response format but supports JSON
    mode, which requires the output format in the prompt. Metadata is optional:
    a failing LLM must never abort ingestion.
    """
    if not cfg.llm_api_key:
        return RunnableLambda(lambda *_: {})

    schema_hint = (
        "Return ONLY a JSON object with these keys: "
        "title (string), author (string), year (integer), filiere (string), "
        "encadrant (string), company (string), keywords (array of strings). "
        "Use empty values when unknown.\n\n"
    )

    try:
        chain = get_langchain_chat_model(cfg).with_structured_output(
            METADATA_SCHEMA, method="json_mode"
        )
    except Exception as exc:  # pragma: no cover - provider/config dependent
        logger.warning("Metadata chain unavailable (%s); using existing metadata.", exc)
        return RunnableLambda(lambda *_: {})

    def _run(prompt: str) -> dict:
        try:
            return chain.invoke(schema_hint + prompt) or {}
        except Exception as exc:  # pragma: no cover - network dependent
            logger.warning("Metadata proposal failed (%s); continuing.", exc)
            return {}

    return RunnableLambda(_run)


def get_ingest_components(
    cfg: Settings = settings,
) -> tuple[Any, PgVectorIndex]:
    """Return the cached ``(graph, vector_index)`` pair."""
    global _components
    if _components is None:
        with _lock:
            if _components is None:
                cfg.ensure_directories()
                # Share the retrieval index with POST /chat: same table and
                # embedding model.
                index = get_retrieval_index(cfg)
                decision = JevDecisionClient(cfg)
                graph = build_graph(
                    metadata_chain=_metadata_chain(cfg),
                    store=index,
                    filiere_classifier=(
                        decision.classify_filiere if decision.enabled else None
                    ),
                )
                _components = (graph, index)
    return _components


def _metadata_fields(
    proposal: dict, existing: dict, metadata_mode: str = "auto"
) -> dict:
    """Turn the graph's proposal into ``documents`` columns.

    In manual mode the admin values are authoritative, so nothing is written
    back even if a metadata proposal somehow reaches this function.
    """
    if metadata_mode == "manual":
        return {}

    merged = merge_existing(
        dict(proposal or {}),
        {**existing, "title": existing.get("name")},
    )
    final = finalize(merged)

    fields: dict[str, Any] = {}
    if final["title"]:
        fields["name"] = final["title"]
    if final["author"]:
        fields["author"] = final["author"]
    if final["year"]:
        fields["year"] = final["year"]
    if final["filiere"] in FILIERES:
        fields["filiere"] = final["filiere"]
    if final["encadrant"]:
        fields["encadrant"] = final["encadrant"]
    if final["company"]:
        fields["company"] = final["company"]

    keywords = final["keywords"]
    if keywords:
        fields["keywords"] = (
            ", ".join(keywords) if isinstance(keywords, list) else str(keywords)
        )
    return fields


def process_document(
    document_id: int,
    cfg: Settings = settings,
    *,
    graph: Any = None,
    index: Optional[PgVectorIndex] = None,
) -> IngestResult:
    """Ingest one document with the LangGraph pipeline and update its status."""
    stage = "fetch"
    try:
        with connection(cfg) as conn:
            document = get_document(conn, document_id)
            if document is None:
                raise IngestionError(f"Document #{document_id} not found.")
            set_status(
                conn,
                document_id,
                "running",
                {"stage": "starting", "started_at": _now_iso()},
            )

        if graph is None or index is None:
            cached_graph, cached_index = get_ingest_components(cfg)
            graph = graph or cached_graph
            index = index or cached_index

        stage = "resolve_pdf"
        pdf_path = resolve_document_pdf(document, cfg)
        metadata_mode = document.get("metadata_mode") or "auto"

        stage = "graph"
        out = graph.invoke(
            {
                "path": str(pdf_path),
                "document_id": document_id,
                "metadata_mode": metadata_mode,
            },
            config={"configurable": {"thread_id": f"document-{document_id}"}},
        )

        if out.get("duplicate"):
            detail = {
                "stage": "duplicate",
                "sha256": out.get("sha256"),
                "finished_at": _now_iso(),
            }
            with connection(cfg) as conn:
                set_status(conn, document_id, "error", detail)
            return IngestResult(
                document_id=document_id,
                status="duplicate",
                name=document["name"],
                detail=detail,
                error=(
                    "Ce PDF est déjà indexé sous un autre document "
                    f"(sha256={out.get('sha256')})."
                ),
            )

        fields = _metadata_fields(
            out.get("metadata") or {}, document, metadata_mode
        )
        if fields:
            with connection(cfg) as conn:
                update_document(conn, document_id, fields)
            document = {**document, **fields}

        n_chunks = int(out.get("n_chunks") or 0)
        detail = {
            "stage": "done" if n_chunks else "no_text",
            "pages": len(out.get("pages") or []),
            "chunks": n_chunks,
            "sha256": out.get("sha256"),
            "metadata": out.get("metadata") or {},
            "metadata_mode": metadata_mode,
            "finished_at": _now_iso(),
        }
        if n_chunks:
            status = "indexed"
        else:
            status = "error"
            detail["error"] = (
                "Aucun texte exploitable dans le PDF. "
                "S'il est scanné, installez rapidocr-onnxruntime."
            )

        with connection(cfg) as conn:
            set_status(conn, document_id, status, detail)

        return IngestResult(
            document_id=document_id,
            status=status,
            name=document.get("name", ""),
            chunks=n_chunks,
            detail=detail,
            error=detail.get("error"),
        )

    except Exception as exc:
        logger.exception(
            "Graph ingestion failed for document %s at stage %s", document_id, stage
        )
        try:
            if index is not None:
                index.delete_document(document_id)
        except Exception:
            logger.exception("Failed to clean up vectors for document %s", document_id)
        try:
            with connection(cfg) as conn:
                set_status(
                    conn,
                    document_id,
                    "error",
                    {"stage": stage, "error": str(exc), "failed_at": _now_iso()},
                )
        except Exception:
            logger.exception("Failed to set error status for document %s", document_id)
        if isinstance(exc, IngestionError):
            raise
        raise IngestionError(
            f"Ingestion failed at stage '{stage}': {exc}"
        ) from exc


def reindex_document(document_id: int, cfg: Settings = settings) -> IngestResult:
    """Delete the document's vectors, then run the graph again."""
    graph, index = get_ingest_components(cfg)
    index.delete_document(document_id)
    with connection(cfg) as conn:
        set_status(conn, document_id, "waiting", {"stage": "reindex"})
    return process_document(document_id, cfg, graph=graph, index=index)
