"""pgvector-backed chunk store used for retrieval and document cleanup.

Chunks live in the ``chunks`` table of the same PostgreSQL database as users,
messages and documents. Search uses cosine distance (``<=>``), which matches
the semantics of the previous Chroma collection (``hnsw:space=cosine``).
"""

from __future__ import annotations

import threading
from typing import Any, Optional

from ..config import Settings, settings
from ..db import connection
from .embeddings import EmbeddingProvider, get_embeddings


def _vector_literal(vector: list[float]) -> str:
    """Format an embedding for a ``%s::vector`` parameter."""
    return "[" + ",".join(repr(float(value)) for value in vector) + "]"


class PgVectorIndex:
    """Thin abstraction over the ``chunks`` table.

    Connections are short-lived (one per call), so the index can be shared by
    FastAPI workers and by concurrent ingestion jobs without a file lock.
    """

    def __init__(
        self,
        cfg: Settings = settings,
        embeddings: Optional[EmbeddingProvider] = None,
    ) -> None:
        self.cfg = cfg
        self.embeddings = embeddings if embeddings is not None else get_embeddings(cfg)

    def query_chunks(self, query: str, n_results: int = 5) -> dict[str, Any]:
        """Return the nearest chunks in Chroma's result shape.

        Keeping the ``ids/documents/metadatas/distances`` shape means callers
        such as ``POST /chat`` do not need to know which store is used.
        """
        # Instruction-aware providers (Qwen3-Embedding) prefix queries but not
        # documents; others expose only ``encode``.
        encode_query = getattr(self.embeddings, "encode_query", None)
        vectors = (
            encode_query([query])
            if callable(encode_query)
            else self.embeddings.encode([query])
        )
        query_vector = _vector_literal(vectors[0])
        with connection(self.cfg) as conn:
            rows = conn.execute(
                """
                SELECT c.id,
                       c.content,
                       c.page,
                       c.embedding <=> %s::vector AS distance,
                       d.id       AS document_id,
                       d.name     AS title,
                       d.author,
                       d.year,
                       d.filiere::text AS filiere,
                       d.encadrant,
                       d.company,
                       d.keywords
                FROM chunks c
                JOIN documents d ON d.id = c.document_id
                ORDER BY distance
                LIMIT %s
                """,
                (query_vector, max(1, int(n_results))),
            ).fetchall()

        result: dict[str, Any] = {
            "ids": [[]],
            "documents": [[]],
            "metadatas": [[]],
            "distances": [[]],
        }
        for row in rows:
            result["ids"][0].append(row["id"])
            result["documents"][0].append(row["content"])
            result["metadatas"][0].append(
                {
                    # Metadata is read from ``documents`` at query time, so it
                    # is always in sync with the admin-facing CRUD.
                    "document_id": row["document_id"],
                    "title": row["title"] or "",
                    "author": row["author"] or "",
                    "year": row["year"],
                    "filiere": row["filiere"] or "",
                    "encadrant": row["encadrant"] or "",
                    "company": row["company"] or "",
                    "keywords": row["keywords"] or "",
                    "page": row["page"],
                }
            )
            result["distances"][0].append(float(row["distance"]))
        return result

    def search_documents(
        self,
        *,
        query: Optional[str] = None,
        filiere: Optional[str] = None,
        year: Optional[int] = None,
        encadrant: Optional[str] = None,
        author: Optional[str] = None,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        """Exact metadata search over ``documents`` (no embeddings).

        Questions such as "which reports from GEE in 2024?" are answered
        exactly by SQL; cosine search only finds passages that happen to
        mention those words. Every value is a bound parameter and the only
        interpolated text is a fixed column fragment.
        """
        clauses: list[str] = []
        params: list[Any] = []

        if filiere:
            clauses.append("d.filiere::text = %s")
            params.append(filiere)
        if year:
            clauses.append("d.year = %s")
            params.append(int(year))
        if encadrant:
            clauses.append("d.encadrant ILIKE %s")
            params.append(f"%{encadrant}%")
        if author:
            clauses.append("d.author ILIKE %s")
            params.append(f"%{author}%")
        if query:
            like = f"%{query}%"
            clauses.append(
                "(d.name ILIKE %s OR d.keywords::text ILIKE %s "
                "OR d.company ILIKE %s)"
            )
            params.extend([like, like, like])

        where = " AND ".join(clauses) or "TRUE"
        params.append(max(1, min(int(limit), 25)))

        with connection(self.cfg) as conn:
            rows = conn.execute(
                f"""
                SELECT d.id AS document_id,
                       d.name AS title,
                       d.author,
                       d.year,
                       d.filiere::text AS filiere,
                       d.encadrant,
                       d.company,
                       d.keywords
                FROM documents d
                WHERE {where}
                ORDER BY d.year DESC NULLS LAST, d.name
                LIMIT %s
                """,
                tuple(params),
            ).fetchall()
        return [dict(row) for row in rows]

    def has_sha256(self, digest: str) -> bool:
        """Whether this PDF content has already been indexed."""
        with connection(self.cfg) as conn:
            row = conn.execute(
                "SELECT 1 FROM chunks WHERE sha256 = %s LIMIT 1", (digest,)
            ).fetchone()
        return row is not None

    def delete_document(self, document_id: int | str) -> int:
        """Delete every chunk belonging to ``document_id``."""
        with connection(self.cfg) as conn:
            cursor = conn.execute(
                "DELETE FROM chunks WHERE document_id = %s", (int(document_id),)
            )
            return cursor.rowcount

    def add_chunks(
        self,
        chunks: list[Any],
        *,
        ids: list[str],
        document_id: int | str,
        sha256: str,
    ) -> int:
        """Embed and insert LangChain ``Document`` chunks for one document."""
        if not chunks:
            return 0
        if len(chunks) != len(ids):
            raise ValueError("chunks and ids must have the same length")

        # PostgreSQL text cannot store NUL bytes; strip them defensively in
        # case a caller bypassed ``graph.clean_text``.
        contents = [
            (chunk.page_content or "").replace("\x00", " ") for chunk in chunks
        ]
        vectors = self.embeddings.encode(contents)
        rows = []
        for chunk, chunk_id, vector, content in zip(
            chunks, ids, vectors, contents
        ):
            rows.append(
                (
                    chunk_id,
                    int(document_id),
                    int((chunk.metadata or {}).get("page") or 0),
                    content,
                    sha256,
                    _vector_literal(vector),
                )
            )

        with connection(self.cfg) as conn:
            # Reindexing can produce fewer chunks: replace the document's rows
            # in the same transaction as the insert.
            conn.execute(
                "DELETE FROM chunks WHERE document_id = %s", (int(document_id),)
            )
            conn.cursor().executemany(
                """
                INSERT INTO chunks
                    (id, document_id, page, content, sha256, embedding)
                VALUES (%s, %s, %s, %s, %s, %s::vector)
                ON CONFLICT (id) DO UPDATE SET
                    document_id = EXCLUDED.document_id,
                    page        = EXCLUDED.page,
                    content     = EXCLUDED.content,
                    sha256      = EXCLUDED.sha256,
                    embedding   = EXCLUDED.embedding
                """,
                rows,
            )
        return len(rows)

    def chunk_count(self, document_id: int | str | None = None) -> int:
        """Number of indexed chunks, optionally scoped to one document."""
        with connection(self.cfg) as conn:
            if document_id is None:
                row = conn.execute("SELECT count(*) AS n FROM chunks").fetchone()
            else:
                row = conn.execute(
                    "SELECT count(*) AS n FROM chunks WHERE document_id = %s",
                    (int(document_id),),
                ).fetchone()
        return int(row["n"])


_retrieval_index: Optional[PgVectorIndex] = None
_retrieval_lock = threading.Lock()


def get_retrieval_index(cfg: Settings = settings) -> PgVectorIndex:
    """Process-wide cached index used by ``POST /chat`` and ingestion."""
    global _retrieval_index
    if _retrieval_index is None:
        with _retrieval_lock:
            if _retrieval_index is None:
                cfg.ensure_directories()
                _retrieval_index = PgVectorIndex(cfg, get_embeddings(cfg))
    return _retrieval_index
