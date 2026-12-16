-- Switch chunk embeddings from 384 to 1024 dimensions.
--
-- Required when EMBEDDING_PROVIDER=openrouter (Qwen3-Embedding-8B). The model
-- outputs 4096 dimensions; EMBEDDING_DIMENSIONS=1024 uses its MRL truncation
-- so the vectors still fit a pgvector HNSW index (max 2,000 dimensions).
--
-- Old vectors are incompatible with the new model, so they are deleted:
-- reindex every document afterwards (POST /documents/{id}/reindex).
--
--   docker exec -i my-postgres psql -U postgres -d rag_db -v ON_ERROR_STOP=1 < database/13_embedding_dimensions.sql

BEGIN;

DELETE FROM chunks;
DROP INDEX IF EXISTS idx_chunks_embedding;
ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(1024);

CREATE INDEX IF NOT EXISTS idx_chunks_embedding
    ON chunks USING hnsw (embedding vector_cosine_ops);

COMMIT;