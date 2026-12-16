# RAG Université — research-paper assistant

Starter project for a RAG (Retrieval-Augmented Generation) system over the
university's research papers.

| Part | Status |
| --- | --- |
| **Database** | `rag_db` inside the running `my-postgres` container (`pgvector/pgvector:pg18`), schema + example rows + pgvector chunk index |
| **Backend** | FastAPI in `backend/main.py` — JWT auth, admin users CRUD, documents CRUD, PDF upload/ingestion, retrieval + answer generation (`POST /chat`), and persistent chat histories/messages |
| **Frontend** | New interface in `frontend2/frontend/` (indigo/slate Tailwind UI, campus-photo login, full admin console) and the original app in `frontend/` — both connected to the real backend |

## Project layout

```
backend/
  main.py              FastAPI assembly: CORS, routers, /health
  requirements.txt     Python dependencies
  app/
    config.py          environment settings (.env)
    db.py              PostgreSQL helpers
    deps.py            get_db, JWT, current-user/admin dependencies
    schemas.py         Pydantic request/response contracts
    routers/
      auth.py          POST /login, GET /me
      users.py         /admin/users CRUD
      documents.py     /admin/documents CRUD, POST /add, file endpoints
      ingestion.py     /documents upload, status, reindex, metadata, delete
      chat.py          POST /chat (retrieval, answer, persistence)
      histories.py     /history and /messages for the chat UI
    services/
      documents.py     PDF storage, registration, metadata, delete
      ingestion.py     LangGraph runner, statuses, reindex
    rag/
      graph.py         LangGraph ingestion (PDF -> chunks -> pgvector)
      llm.py           OpenRouter/DeepSeek chat provider + LangChain model
      embeddings.py    embeddings: local sentence-transformers or OpenRouter/Qwen
      store.py         pgvector chunks table + cached retrieval index
      metadata.py      metadata validation/merge helpers
      validation.py    magic-byte PDF validation
      chat.py          RAG prompt construction and answer generation
  tests/               pytest suite (graph, prompts, validation, metadata, store)
  data/                backend runtime data (git-ignored)
database/
  01_create_database.sql
  02_schema.sql      final schema (users, documents, history, citation, messages)
  03_seed.sql        example data (passwords hashed with pgcrypto/bcrypt)
  04_document_files.sql       historical (superseded)
  05_filiere_enum.sql         historical migration
  06_documents_metadata.sql   historical migration
  07_document_files_integrity.sql  historical (superseded)
  08_move_pdfs_to_disk.py     one-time migration of old DB-stored PDFs to ./pdf
  09_ingestion.sql            keywords, status_detail, validated columns
  10_metadata_mode.sql        auto/manual metadata filling mode on documents
  11_pgvector.sql             `chunks` table + HNSW cosine index (pgvector)
  12_migrate_chroma_to_pgvector.py  one-time copy of old Chroma vectors
pdf/                  uploaded PDFs, named pdf/<sha256>.pdf
frontend/
  src/
    mock/api.js      local mock histories used by the chat UI
    context/         auth session
    components/      Sidebar, Icon, ProtectedRoute
    pages/           LoginPage, ChatPage, AdminPage
    styles.css
  package.json
frontend2/frontend/   new React 19 + Tailwind interface (login, chat, admin)
  public/campus.png   login background photo
  src/
    api/client.js      fetch client for every backend endpoint
    components/        Sidebar, ui primitives, AdminShell, ProtectedRoute
    pages/             LoginPage, ChatPage, AdminPage, Dashboard/Users/Documents/Settings
    context/           auth session
bd/                  local PostgreSQL data volume for the Docker container
```

## Database

The container is already running and its data lives in `./bd`. PDFs live in
`./pdf` (`C:\Users\Nitro5\Desktop\project\pdf`), **not** in PostgreSQL. The
container must use the `pgvector/pgvector:pg18` image (same PostgreSQL 18 data
directory as the official image):

```bash
docker run -d --name my-postgres \
  -e POSTGRES_PASSWORD=123 -p 5432:5432 \
  -v "C:\Users\Nitro5\Desktop\project\bd:/var/lib/postgresql" \
  pgvector/pgvector:pg18
```

```bash
# If the container is stopped:
docker start my-postgres

# Fresh database: create it, then the final schema and example data.
docker exec -i my-postgres psql -U postgres -v ON_ERROR_STOP=1 < database/01_create_database.sql
docker exec -i my-postgres psql -U postgres -d rag_db -v ON_ERROR_STOP=1 < database/02_schema.sql
docker exec -i my-postgres psql -U postgres -d rag_db -v ON_ERROR_STOP=1 < database/03_seed.sql
# Vector storage (requires the pgvector image below).
docker exec -i my-postgres psql -U postgres -d rag_db -v ON_ERROR_STOP=1 < database/11_pgvector.sql

# Existing database from the old "PDF inside PostgreSQL" architecture:
# moves any document_files rows to ./pdf, updates documents, drops the table.
python database/08_move_pdfs_to_disk.py
```

> Migrations `04`–`07` are historical. Do not run them on the current schema
> (they were already applied before migration `08`). Reseeding with `03_seed.sql`
> does not delete files already present in `pdf/`.
>
> Migration `13` switches `chunks.embedding` from 384 to 1024 dimensions for
> Qwen3-Embedding-8B (`EMBEDDING_PROVIDER=openrouter`). It deletes existing
> vectors, so reindex every document afterwards. Skip it if you keep the local
> 384-dim sentence-transformers model.

### Demo accounts

| Role | Email | Password |
| --- | --- | --- |
| Admin | `admin@ensam.edu.ma` | `admin123` |
| User | `user@ensam.edu.ma` | `user123` |
| User | `lina@ensam.edu.ma` | `lina123` |

Passwords in the database are bcrypt hashes created with
`crypt(password, gen_salt('bf'))`; the plain values above exist only as demo
credentials.

### Schema notes

- `users`, `history`, `messages`, `citation` follow the original specification.
- `documents` holds the research-paper metadata **and** the file metadata:
  `name`, `filiere`, `encadrant`, `author`, `year`, optional `company`,
  `status`, `file_path`, `file_name`, `file_size`, `sha256`, `uploaded_at`.
- PDF files live on disk in `pdf/`, named `pdf/<sha256>.pdf`; `file_path` is the
  relative path. The original uploaded name is kept in `file_name`.
- `sha256` is the PDF content hash, computed by the backend before insertion and
  enforced `UNIQUE` when present. An identical PDF is rejected with **409**
  regardless of its file name, title, author, year, etc.
- `file_size` is the actual uploaded byte count; a check constraint keeps it at
  or below 50 MiB. Metadata-only documents may have `NULL` file fields.
- `documents.status` uses the `document_status` enum:
  `waiting`, `running`, `indexed`, `error` (default `waiting`). For the ingestion
  pipeline, `waiting` is the pending state. `status_detail` (JSONB) records page
  and chunk counts, failed pages, OCR pages, and error stage/message.
- Ingestion adds `keywords` (comma-separated string), `status_detail`, and
  `validated` (document-level human validation flag) to `documents`.
- `documents.metadata_mode` (`auto` | `manual`) records how metadata is filled.
  `auto` lets the ingestion graph propose metadata from the PDF; `manual` keeps
  the admin-entered values authoritative and the LLM never rewrites them, on
  first ingestion or on reindex. Existing rows are backfilled as `manual` by
  migration `10`, because they were created through the manual admin form.
- `documents.filiere` and `citation.filiere` use the `filiere_enum` type:
  `IATD`, `GED`, `CIVIL`, `GEE`, `GIP`, `GI-ILSI`, `GME`, `GMP`, `GMS`,
  `GM-CISM`, `UNKNOWN`. The API rejects any other value with **422**.
  `UNKNOWN` is the automatic classifier's "needs admin review" state; it is
  never used as a silent default for a real filière.
- `messages.sender` (`'human' | 'ai'`) was added because the conversation rule
  (human → ai → human …) needs to know who wrote each message.
- `messages.meta_data` references `citation.id`; editing a human message deletes
  every later message in that history to preserve the alternation.

## Backend

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt

uvicorn backend.main:app --reload --port 8000
```

- Swagger UI: <http://localhost:8000/docs>
- Implemented endpoints: `POST /login`, `GET /me`, all `/admin/users*`,
  all `/admin/documents*`, `POST /add`, and the document file endpoints
  `GET|PUT|DELETE /admin/documents/{id}/file`.
- The document `filiere` is validated against the PostgreSQL `filiere_enum`
  type, and `status` against `document_status`, in request bodies and multipart
  forms. Invalid values return **422**.
- `POST /chat` authenticates the user or admin, embeds the message with the same
  configured embeddings model used for indexing, retrieves the top 6 `chunks`, and
  generates an answer with the configured LLM (OpenRouter/Qwen by default via
  `app/rag/llm.py`).
- The LLM prompt contains a system instruction to answer **only** from the
  retrieved chunks, the numbered retrieved context, the recent conversation
  history, and the user question. Retrieved text and history are delimited and
  treated as untrusted data.
- The response returns the generated `answer`, the numbered `results` (text,
  page, section, document metadata, distance/score), the model name and the
  echoed `history_id`.
- `POST /chat` persists the exchange: when `history_id` is omitted it creates a
  conversation (titled from the question), stores the human message and the AI
  answer, and attaches a citation built from the best retrieved chunk. The
  response includes `history_id`, `user_message` and `answer_message` so the UI
  can render the saved rows immediately.
- Conversation endpoints: `GET/POST /history`, `PATCH/DELETE /history/{id}`,
  `GET /history/{id}/messages`, `GET /messages?history_id=`, and
  `PATCH/DELETE /messages/{id}`. Editing a human message deletes every later
  message (keeping the `human → ai → human` alternation); deleting a message
  removes it and the messages that followed; orphaned citation rows are cleaned
  up with them.
- `POST /chat/stream` runs the same pipeline and streams the answer as
  Server-Sent Events: `status` (`retrieving`/`generating`), `start` (saved
  human message + `history_id`), `meta` (route/sufficiency), `token` (answer
  delta), then `done` (saved AI message, citation, results) or `error`. The
  human message is saved before generation; an interrupted stream saves an
  "interrupted" AI message so the history keeps the `human → ai` alternation.
  `/chat` remains for non-streaming clients and is the UI fallback.
- Passwords are verified and hashed inside PostgreSQL with `pgcrypto`
  (`crypt()` / `gen_salt('bf')`), so no plain-text password is stored.
- **PDF binaries are stored on disk** in `pdf/` (default
  `<project>/pdf`), named `pdf/<sha256>.pdf`. `documents.file_path` points to
  the file; `file_name`, `file_size`, `sha256` and `uploaded_at` live on the
  document row. Nothing is stored as `BYTEA`.
- On upload, the backend computes the SHA-256 **before** writing the file,
  compares it with all documents, and only then stores the file and document.
  An existing hash returns **409** with the existing document id/name, and no
  document row is created.
- Uploads are limited to **50 MB** and must be PDFs. The DB also has a
  `file_size <= 52428800` check as a second guard.
- CORS origins come from `CORS_ORIGINS` (default: the Vite dev server on 5173).

### Ingestion engine

The API runs the **LangGraph ingestion graph** in `backend/app/rag/graph.py`;
`backend/app/services/ingestion.py` wraps it and handles PostgreSQL statuses,
metadata, vector cleanup and reindex. It writes to the same `chunks` table and
embedding model used by `/chat`, so retrieval needs no second index. Chunk
metadata (title, author, filière, encadrant) is read from `documents` at query
time, so admin edits are reflected immediately.

- Upload flow: `POST /add` stores the PDF + row, then the frontend calls
  `POST /documents/{id}/reindex`, which runs the graph as a background task.
- Status: `waiting → running → indexed` (or `error` with the failing stage in
  `status_detail`).
- Scanned PDFs use RapidOCR (`rapidocr-onnxruntime`); a PDF with no extractable
  text ends as `error` with an explicit `status_detail.error`.
- The metadata proposal uses the provider's JSON mode; if the LLM is unavailable the
  admin-entered metadata is kept and ingestion still succeeds.
- **Filière classification:** an explicit code/full name on the cover page wins;
  otherwise the Jev decision model picks among the labelled filières and returns
  `UNKNOWN` below the `0.6` confidence threshold. `UNKNOWN` appears in the admin
  UI for correction and is never silently replaced by `GI-ILSI`.
- Existing documents can be reclassified without re-embedding (only the
  `documents.filiere` column changes):
  `python database/15_reclassify_filieres.py --only-default --apply` (dry-run
  without `--apply`; a JSON backup is written first).

### Chat decision layer

`POST /chat` runs `backend/app/rag/chat_graph.py` unless the request sets
`"mode": "baseline"`:

```
guard (regex) ─ small talk → short model reply
   └ otherwise → judge (Jev: needs_history + conversational)
        ├─ conversational → short model reply
        └─ prepare (rewrite + filters)
             ├─ rag      → pgvector top-k → grade (Jev) ─┬─ sufficient → generate
             │                                           └─ not        → abstain
             └─ metadata → SQL search on documents → generate
```

There is deliberately **no pre-retrieval topic routing**: a model that cannot
see the corpus must not decide whether a question is valid. It refused a valid
SSIM question and misreads topic changes inside a conversation. Greetings and
acknowledgments are matched by an anchored regex (or flagged `conversational`
by Jev); every other message retrieves, and the post-retrieval grader decides
if the corpus can answer.

- **Small talk** (`ok thank you`, `merci`, `got it`) skips retrieval and gets a
  short natural reply from `REWRITE_MODEL`, with a canned language-aware
  fallback. An off-topic *question* (e.g. weather) is not small talk: it still
  retrieves and abstains, so the corpus is never bypassed for facts.

- **Jev** (`typesafe/jev-1.14`) answers typed `choice`/`noul` questions, not
  prose. It is used for three harmless decisions: whether the message needs
  history (rewrite signal), whether it is small talk, and passage
  relevance/citation. A wrong answer costs a rewrite or a worse query — never
  a refusal.
- **Metadata vs. vector** is chosen only when the rewrite extracted an explicit
  filière/supervisor/author filter. A bare year is not enough: `"et pour 2023 ?"`
  stays on vector retrieval. The rewrite's cheap cue detection only decides
  whether to run the rewrite model.
- **Rewriting** must emit a query string, which Jev cannot do, so it uses
  `REWRITE_MODEL` (a regular chat model). It runs for follow-ups that need
  history and for likely listing questions, and ignores previous turns when the
  message starts a new topic.
- **Fail-open:** if Jev times out, refuses or returns malformed JSON, the graph
  keeps all passages and falls back to the raw message, so a decision-model
  outage never breaks chat.
- The response exposes `route`, `standalone_query` and `sufficient` for
  debugging; `mode: "baseline"` compares the two pipelines on the same question.
- Citation rows come from the passage Jev selected, not blindly from the first
  retrieved chunk.

### Backend environment variables

| Variable | Default |
| --- | --- |
| `DATABASE_URL` | `postgresql://postgres:123@127.0.0.1:5432/rag_db` |
| `JWT_SECRET_KEY` | `dev-only-change-me` (change outside development) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` (24 hours) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` |
| `PDF_DIR` | `<project>/pdf` |
| `DATA_DIR` | `backend/data` |
| `MAX_UPLOAD_MB` | `50` |
| `EMBEDDING_PROVIDER` | `sentence` (`openrouter`/`qwen` for Qwen3-Embedding-8B, `fake` for offline runs) |
| `EMBEDDING_MODEL` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` for `sentence`; `qwen/qwen3-embedding-8b` for `openrouter` |
| `EMBEDDING_DIMENSIONS` | `384` for `sentence`; `1024` for `openrouter` (MRL truncation; must match `chunks.embedding`) |
| `EMBEDDING_BASE_URL` | `https://openrouter.ai/api/v1` for `openrouter` |
| `EMBEDDING_API_KEY` | defaults to the configured OpenRouter key |
| `LLM_PROVIDER` | `auto` (`openrouter` if an OpenRouter key is present, else `deepseek` if a DeepSeek key is present, else `fake`) |
| `LLM_MODEL` | `qwen/qwen4-35b-a3b` for OpenRouter, `deepseek-chat` for DeepSeek |
| `LLM_BASE_URL` | `https://openrouter.ai/api/v1` for OpenRouter, `https://api.deepseek.com` for DeepSeek |
| `OPENROUTER_API_KEY` | from `backend/.env` (also accepts `OPENROUTER-API-KEY-QWEN`) |
| `DEEPSEEK_API_KEY` | from `backend/.env` (also accepts `DEEPSEEK-API-KEY`) |
| `DECISION_ENABLED` | `auto` (on when an OpenRouter key is present; Jev is OpenRouter-only) |
| `DECISION_MODEL` | `typesafe/jev-1.14` (typed Decisions API, no chat completions) |
| `DECISION_API_KEY` | defaults to `OPENROUTER_API_KEY` (never the DeepSeek key) |
| `DECISION_BASE_URL` | `https://openrouter.ai/api/alpha/decisions` |
| `DECISION_TIMEOUT` | `3.0` (seconds per attempt; Jev's median is ~200 ms) |
| `DECISION_THRESHOLD` | `0.5` (minimum `noul` probability to keep a passage) |
| `REWRITE_ENABLED` | `auto` (on when a chat model key is present) |
| `REWRITE_MODEL` | `LLM_MODEL`; `typesafe/jev-router` is a good fast choice (Jev-based, served on chat completions) |

> **Windows + TLS interception (antivirus web shield / corporate proxy):**
> `backend/app/config.py` merges certifi, any existing `SSL_CERT_FILE` bundle and
> the Windows certificate store into `backend/data/ca-bundle.pem`, then points
> `SSL_CERT_FILE` / `REQUESTS_CA_BUNDLE` / `CURL_CA_BUNDLE` at it. This keeps
> `requests`, `httpx` and huggingface model downloads working. Delete the file
> to force a rebuild after a certificate change.

## Ingestion pipeline

1. Upload (`POST /add` or `POST /documents`) validates the PDF magic bytes, size
   and SHA-256, then stores `pdf/<sha256>.pdf` and the `documents` row.
2. `POST /documents/{id}/reindex` runs the LangGraph graph in a background task:
   hash → load text (RapidOCR fallback for scans) → metadata proposal → split →
   embed → insert into `chunks` (pgvector).
3. The runner updates `documents.status` (`waiting` → `running` →
   `indexed`/`error`) and merges metadata into the row. Retrieval joins
   `documents`, so chunk metadata never drifts.
4. Reindexing replaces the document's vectors (`{document_id}:c:{n}` ids);
   deleting a document cascades to its vectors and also removes the row and PDF.

FastAPI ingestion routes are mounted under `/documents` with admin auth.

### Tests

```powershell
python -m pytest -q
```

Coverage: LangGraph ingestion (native, scanned/OCR, duplicate, idempotent
reindex), the chat prompt, PDF validation, metadata helpers. Tests use fake
embeddings and a fake LLM; no PostgreSQL, network or model download is required.

### Declared endpoints

| Area | Endpoints |
| --- | --- |
| Health | `GET /health` |
| Auth | `POST /login`, `GET /me` |
| Chat / RAG | `POST /chat`, `POST /chat/stream` (SSE) |
| Conversations | `GET/POST /history`, `PATCH/DELETE /history/{id}`, `GET /history/{id}/messages`, `GET /messages?history_id=`, `PATCH/DELETE /messages/{id}` |
| Admin users | `GET/POST /admin/users`, `GET/PATCH/DELETE /admin/users/{id}` |
| Admin documents | `GET/POST /admin/documents`, `GET/PATCH/DELETE /admin/documents/{id}`, `GET/PUT/DELETE /admin/documents/{id}/file` |
| Upload | `POST /add` (single file, `metadata_mode=auto\|manual`), `POST /add/bulk` (several files, always auto), `POST /documents` |
| Ingestion | `GET /documents/{id}/status`, `POST /documents/{id}/reindex`, `PATCH /documents/{id}/metadata`, `DELETE /documents/{id}` |

## Frontend

Both apps talk to the same FastAPI backend. Start it first.

### New interface — `frontend2/frontend/`

React 19 + Vite + Tailwind CSS v4 + lucide-react + react-router-dom.

```bash
npm --prefix frontend2/frontend install
npm --prefix frontend2/frontend run dev
```

Open <http://localhost:5173>. The login card is layered over the campus photo
(`public/campus.png`).

- Same demo accounts as below.
- Login, chat (histories, messages, citations) and the admin console all use the
  real API; conversations survive a refresh.
- Chat: create/rename/delete histories, edit a user message (drops the messages
  that followed), delete messages, source cards for the latest answer, and a
  cursor-blocked **Paramètres** button for non-admins.
- Admin: dashboard with live counts, user CRUD, document CRUD, PDF upload with
  auto/manual metadata, download, reindex polling and status badges.
- Vite proxies `/api/*` to `http://127.0.0.1:8000`, stripping `/api`
  (`frontend2/frontend/vite.config.js`).

### Original interface — `frontend/`

Start the backend first, then:

```bash
npm --prefix frontend install
npm --prefix frontend run dev
```

Open <http://localhost:5173>.

- **Login and the admin panel call the real FastAPI backend.** Use the
  demo-account buttons on the login page (the database accounts above).
- The user list, user CRUD, document list and document CRUD come from
  PostgreSQL.
- Adding a document requires a PDF. Choose the metadata filling mode:
  **Automatique (IA)** extracts the metadata from the PDF after ingestion, or
  **Manuel** requires the **Filière** select (`IATD`, `GED`, `CIVIL`, `GEE`,
  `GIP`, `GI-ILSI`, `GME`, `GMP`, `GMS`, `GM-CISM`, `UNKNOWN`), **Auteur**,
  **Année**, **Entreprise** and **Encadrant** fields (the LLM never overwrites
  them).
- Select **several PDFs at once** to bulk-add them (`POST /add/bulk`): the
  manual option is disabled and every file is filled automatically.
- Saving posts multipart data to `/add`, which computes the SHA-256, writes the
  PDF to `pdf/<sha256>.pdf`, and stores the path/hash metadata in `documents`.
- The documents table shows author + company, filière, encadrant, year and a
  colored status badge.
- Editing a document can replace its PDF (`PUT /admin/documents/{id}/file`);
  documents with a stored PDF get a download button.
- The chat UI streams answers from `POST /chat/stream` (falling back to
  `POST /chat`), renders tokens and Markdown/LaTeX live, and shows the
  retrieved passages as numbered source cards (page, document title,
  author/encadrant/filière/year and snippet).
- Chat histories and message storage still use `src/mock/api.js` with
  localStorage (`rag_mock_db_v1`). The backend answer is stored in that local
  mock conversation; implementing server-side history/message endpoints and
  wiring them up is the next step.
- The session is stored under `rag_session_v2`. Old mock sessions are ignored;
  log in again with a database account.
- The non-admin **Paramètres** button is visible but disabled, with a
  `not-allowed` cursor.
- Vite proxies `/api/*` to `http://127.0.0.1:8000`, stripping the `/api` prefix.
- Production build: `npm --prefix frontend run build`.

## Next steps

1. Optionally stream the LLM answer to the UI.
2. Persist the retrieved source cards per AI message (JSONB column) so the
   three-card source view survives a refresh.
3. Support attaching documents from the chat bar.
