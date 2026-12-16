-- Add an UNKNOWN label for documents the automatic classifier cannot place.
-- Run standalone (the new enum value must be committed before it is used):
--   docker exec -i my-postgres psql -U postgres -d rag_db -v ON_ERROR_STOP=1 \
--     < database/14_unknown_filiere.sql

ALTER TYPE filiere_enum ADD VALUE IF NOT EXISTS 'UNKNOWN';
