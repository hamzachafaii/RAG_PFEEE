-- pgvector-backed chunk storage.
-- Run against rag_db (requires the pgvector Postgres image):
--   docker exec -i my-postgres psql -U postgres -d rag_db -v ON_ERROR_STOP=1 < database/11_pgvector.sql
--
-- The embedding dimension must match EMBEDDING_DIMENSIONS (384 for the default
-- sentence-transformers model). If you switch to Qwen3-Embedding-8B through
-- OpenRouter, run database/13_embedding_dimensions.sql instead (1024 dims).

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS chunks (
    id          TEXT PRIMARY KEY,                    -- "42:c:0"
    document_id INTEGER NOT NULL
                REFERENCES documents(id) ON DELETE CASCADE,
    page        INTEGER NOT NULL DEFAULT 0,
    content     TEXT NOT NULL,
    sha256      TEXT NOT NULL DEFAULT '',            -- source PDF hash
    embedding   vector(384) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks (document_id);
CREATE INDEX IF NOT EXISTS idx_chunks_sha256   ON chunks (sha256);

-- Cosine distance, matching the previous Chroma collection (hnsw:space=cosine).
CREATE INDEX IF NOT EXISTS idx_chunks_embedding
    ON chunks USING hnsw (embedding vector_cosine_ops);
