# Architecture

## 1. Components

```
                       ┌─────────────────────────────┐
  Browser ───────────▶ │  web  (Next.js, App Router) │  :3000
                       └──────────────┬──────────────┘
                                      │ REST /api/v1 (JSON, CORS-restricted)
                       ┌──────────────▼──────────────┐        ┌──────────────┐
                       │  api  (FastAPI, async)      │──────▶ │ OpenAlex     │
                       │  routers → services →       │  httpx │ Semantic     │
                       │  retrieval / rag / optim.   │ retry  │ Scholar      │
                       └───┬───────────────┬─────────┘        └──────────────┘
              enqueue job  │               │ SQLAlchemy async (asyncpg)
                       ┌───▼────┐   ┌──────▼──────────────────┐
                       │ redis  │   │ db  PostgreSQL 17       │
                       └───┬────┘   │     + pgvector (HNSW)   │
                           │        └──────▲──────────────────┘
                       ┌───▼───────────────┴─────────┐        ┌──────────────┐
                       │ worker (Dramatiq)           │──────▶ │ OA PDF hosts │
                       │ PDF download → PyMuPDF →    │        └──────────────┘
                       │ chunk → embed → persist;    │
                       │ experiment runs             │──────▶  LLM provider (optional)
                       └─────────────────────────────┘
```

| Service | Technology | Responsibility |
|---|---|---|
| `web` | Next.js (TypeScript strict), Tailwind, shadcn/ui, TanStack Query, RHF+Zod, Recharts | UI: Dashboard, Discover, Library, Analyze, Optimization Lab |
| `api` | FastAPI, Pydantic v2, SQLAlchemy 2 async | REST API, validation, RAG orchestration, synchronous optimization |
| `worker` | Dramatiq + Redis | document ingestion, experiment execution |
| `db` | PostgreSQL 17 + pgvector 0.8 | relational data, 384-d vectors (HNSW, cosine), full-text (`tsvector`, GIN) |
| `redis` | Redis 7 | Dramatiq broker |
| `migrate` | Alembic | one-shot schema migration before `api`/`worker` start |

### Backend module boundaries (`backend/app`)

| Module | Depends on | Notes |
|---|---|---|
| `optimization/` | numpy only | **independent research component**: strategies are pure functions, no DB/HTTP, unit-testable |
| `retrieval/` | db, embeddings, optimization.base | hybrid retrieval, converts rows → `Candidate` |
| `rag/` | retrieval, optimization, llm, evaluation | ask pipeline, prompt construction, citation attribution |
| `evaluation/` | optimization | metrics + experiment runner |
| `documents/` | embeddings, workers | extraction, chunking, ingestion pipeline |
| `publications/` | core.http | provider abstraction (OpenAlex primary, Semantic Scholar optional) |
| `collections/` | models | collection membership |
| `api/v1/` | services, schemas | thin routers; ORM entities are never returned directly |
| `llm/`, `embeddings/` | config | pluggable providers |

### Decision: Dramatiq instead of Celery

Dramatiq was chosen because (1) the job types are simple (two actors), (2) it has acks-late,
retries and time limits by default with far less configuration than Celery, (3) its actor model maps
directly onto "process document" / "run experiment", and (4) a `StubBroker` makes tests independent
of Redis. Retries are deliberately disabled at the broker level (`max_retries=0`): failures are
persisted on the `Document` / `ExperimentRun` row with an error message and retried explicitly through
the API (`POST /documents/{id}/retry`), which makes failures diagnosable.

### Decision: embeddings and dimensionality

`sentence-transformers/all-MiniLM-L6-v2` (384-d, CPU-friendly) is the default. The vector column
dimensionality is fixed in the schema (`EMBEDDING_DIM = 384`); the provider refuses to load a model
with a different dimension and the API refuses to start when `EMBEDDING_DIM` differs. Changing the
model to another dimensionality requires a new migration and re-embedding. A deterministic
`hash` provider (feature hashing) exists for tests/offline use only.

### Decision: LLM providers

`LLM_PROVIDER = none | anthropic | openai-compatible`. With `none` (or a missing key) the system
runs in **extractive mode**: it shows the selected passages with citations and clearly states that no
AI answer was generated. `anthropic` uses the official Anthropic SDK (default model
`claude-opus-5-5`, adaptive thinking, configurable effort, server-side refusal fallback).
`openai-compatible` targets self-hosted endpoints (Ollama, vLLM).

## 2. Data flows

### 2.1 Search and save

`GET /publications/search` → OpenAlex `/works?search=…` (timeout 20 s, exponential-backoff retries on
429/5xx/transport errors) → `PublicationRecord` (abstract rebuilt from the inverted index, `None` when
absent) → response with `saved_id` for papers already in the library.
`POST /publications` re-fetches the canonical record by id and upserts `Publication` + `Author` +
`PublicationAuthor` (idempotent on `(source, external_id)`).

### 2.2 Document ingestion (asynchronous)

```
POST /documents/upload  (validate: .pdf, content-type, %PDF- magic, ≤ MAX_UPLOAD_MB)
POST /publications/{id}/ingest | POST /documents/import-url
        │  Document(status=pending) committed, job enqueued
        ▼
worker: pending → downloading (URL only; streamed, size-capped, must be a PDF)
              → extracting (PyMuPDF: lines with font size/bold → headings → section labels;
                            page numbers kept; control chars removed; de-hyphenation)
              → embedding  (section-aware chunking: CHUNK_SIZE_TOKENS / CHUNK_OVERLAP_TOKENS,
                            chunks never cross sections; batch embedding)
              → ready      (chunks + vectors persisted; processing_config recorded)
        any error → failed (error_message, attempts)  →  POST /documents/{id}/retry
```

### 2.3 Question answering (RAG)

```
POST /analysis/sessions/{id}/ask {question, strategy, budget, params, mode}
 1. scope: READY documents of the session's collection
 2. query embedding
 3. candidate retrieval: pgvector cosine top-k  ∪  full-text websearch_to_tsquery top-k
 4. weighted Reciprocal Rank Fusion (HYBRID_SEMANTIC_WEIGHT, RRF_K) → min–max normalized relevance
 5. optional cross-encoder reranking (RERANKER_ENABLED)
 6. context optimization: selected strategy under budget B (hard constraint)
 7. prompt: numbered sources with title/pages/section; strict grounding instructions
 8. generation (LLM) — or extractive mode — or "insufficient evidence" when nothing relevant
    (no READY docs, empty selection, max cosine similarity < MIN_EVIDENCE_SIMILARITY,
     or the LLM replies INSUFFICIENT_EVIDENCE)
 9. citation attribution: [n] markers parsed and validated against the n provided sources;
    invalid markers reported in diagnostics; every Citation row references a real chunk
10. persistence: AnalysisMessage (question + answer, diagnostics, usage) + Citation rows
```

### 2.4 Optimization Lab and experiments

* `POST /optimization/run` / `POST /optimization/compare` — synchronous; `compare` retrieves once and
  runs all strategies on the identical candidate pool. Returns selected chunks with step-level
  diagnostics, rejected chunks with reasons, and context metrics.
* `POST /experiments` stores a grid (strategies × budgets × dataset); `POST /experiments/{id}/runs`
  enqueues a run; the worker writes one `ExperimentResult` per (query, strategy, budget) and a summary
  (mean/std per metric, list of unavailable metrics with reasons).

## 3. Database design

```
publications ──< publication_authors >── authors
     │  └──< collection_publications >── research_collections ──< analysis_sessions ──< analysis_messages ──< citations
     │                                                │                                                       │
     └──< documents ──< document_chunks  ◀────────────┼───────────────────────────────────────────────────────┘
                                                      └──< experiments ──< experiment_runs ──< experiment_results
```

| Table | Key columns / constraints |
|---|---|
| `publications` | UUID pk; `UNIQUE(source, external_id)`; idx on `doi`, `publication_year`; `concepts` JSONB |
| `authors`, `publication_authors` | `UNIQUE(source, external_id)`; composite pk + `position` |
| `research_collections`, `collection_publications` | composite pk `(collection_id, publication_id)`, cascade deletes |
| `documents` | enum `document_status`; `sha256` (dedup), `attempts`, `error_message`, `processing_config` JSONB |
| `document_chunks` | `UNIQUE(document_id, ordinal)`; `embedding vector(384)` with **HNSW (vector_cosine_ops, m=16, ef_construction=64)**; `tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED` with **GIN**; `section`, `page_start/end` |
| `analysis_sessions`, `analysis_messages` | messages store `answer_mode`, `strategy`, `token_budget`, `context_tokens`, `latency_ms`, `usage`, `diagnostics` |
| `citations` | FK to message, chunk and document; `marker`, `excerpt`, pages, `cited_in_answer` |
| `experiments`, `experiment_runs`, `experiment_results` | JSONB grid/dataset; enum `run_status`; per-cell `metrics` JSONB |

Migrations: `backend/alembic/versions/0001_initial_schema.py` (creates the `vector` extension;
downgrade drops tables and enums). `alembic check` reports no drift between models and migrations.

## 4. API boundaries

All endpoints are under `/api/v1` (OpenAPI at `/docs`, `/openapi.json`; exported copy:
`docs/api/openapi.json`). Request/response bodies are Pydantic schemas in `app/schemas`, never ORM
entities. Errors use one envelope:

```json
{ "error": { "code": "not_found | validation_error | conflict | external_service_error | rate_limited | internal_error", "message": "…", "details": null } }
```

| Area | Endpoints |
|---|---|
| Health | `GET /health` (liveness), `GET /ready` (DB, pgvector, Redis) |
| System | `GET /system/info`, `GET /system/stats` |
| Publications | `GET /publications/search`, `GET /publications/external/{provider}/{id}`, `POST /publications`, `GET /publications`, `GET/DELETE /publications/{id}`, `POST /publications/{id}/ingest` |
| Collections | `GET/POST /collections`, `GET/PATCH/DELETE /collections/{id}`, `POST /collections/{id}/publications`, `DELETE /collections/{id}/publications/{pid}` |
| Documents | `POST /documents/upload`, `POST /documents/import-url`, `GET /documents`, `GET/DELETE /documents/{id}`, `GET /documents/{id}/chunks`, `POST /documents/{id}/retry` |
| Analysis (RAG) | `GET/POST /analysis/sessions`, `GET/DELETE /analysis/sessions/{id}`, `POST /analysis/sessions/{id}/ask` |
| Optimization | `GET /optimization/strategies`, `POST /optimization/run`, `POST /optimization/compare` |
| Experiments | `GET/POST /experiments`, `GET/DELETE /experiments/{id}`, `POST/GET /experiments/{id}/runs`, `GET /experiments/runs/{run_id}` |

## 5. Security controls

* CORS restricted to `CORS_ORIGINS`, limited methods/headers; credentials allowed so the session cookie is sent.
* Upload validation: extension, content type, `%PDF-` magic bytes, streamed size limit
  (`MAX_UPLOAD_MB`), sanitized filenames, content-addressed storage (no user-controlled paths).
* URL import: http(s) only, streamed with size cap, response must be a PDF.
* External calls: timeouts, bounded retries, 429 mapped to `rate_limited`.
* Secrets only via environment variables; `.env` is git-ignored; containers run as a non-root user.
* Basic security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).
* Optional shared-password authentication: with `APP_PASSWORD` set, a middleware rejects requests without a
  valid HMAC-signed HttpOnly `rc_session` cookie (issued by `POST /api/v1/auth/login`); the web UI shows a
  login form. One shared password, no per-user accounts.
