"""Integration test for the pgvector store.

Skipped automatically when PostgreSQL / the ``chunks`` table is unavailable.
The test creates and removes its own temporary document row.
"""

import uuid

import pytest

from app.config import settings
from app.db import connection
from app.rag.embeddings import FakeEmbeddings
from app.rag.store import PgVectorIndex


def _database_ready() -> bool:
    try:
        with connection(settings) as conn:
            conn.execute("SELECT 1 FROM chunks LIMIT 1")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _database_ready(), reason="PostgreSQL with the chunks table is not available"
)


def test_chunks_roundtrip_add_query_delete():
    from langchain_core.documents import Document

    store = PgVectorIndex(
        settings, FakeEmbeddings(dim=settings.embedding_dimensions)
    )
    digest = uuid.uuid4().hex
    with connection(settings) as conn:
        document = conn.execute(
            """
            INSERT INTO documents (name, filiere, encadrant, author, year, sha256)
            VALUES (%s, 'GIP', 'Encadrant test', 'Auteur test', 2024, %s)
            RETURNING id
            """,
            ("test-pgvector-store", digest),
        ).fetchone()

    document_id = document["id"]
    ids = [f"{document_id}:c:0", f"{document_id}:c:1"]
    try:
        chunks = [
            Document(page_content="vision par ordinateur", metadata={"page": 1}),
            Document(page_content="traitement du langage", metadata={"page": 2}),
        ]
        assert (
            store.add_chunks(
                chunks, ids=ids, document_id=document_id, sha256=digest
            )
            == 2
        )
        assert store.chunk_count(document_id) == 2
        assert store.has_sha256(digest)

        result = store.query_chunks(
            "vision par ordinateur", n_results=max(store.chunk_count(), 2)
        )
        assert set(ids).issubset(set(result["ids"][0]))
        assert len(result["documents"][0]) == len(result["distances"][0])
        chunk_index = result["ids"][0].index(ids[0])
        metadata = result["metadatas"][0][chunk_index]
        assert metadata["document_id"] == document_id
        assert metadata["title"] == "test-pgvector-store"
        assert metadata["filiere"] == "GIP"
        assert metadata["page"] in (1, 2)

        assert store.delete_document(document_id) == 2
        assert store.chunk_count(document_id) == 0
    finally:
        with connection(settings) as conn:
            conn.execute("DELETE FROM documents WHERE id = %s", (document_id,))
