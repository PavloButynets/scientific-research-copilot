# Scientific Research Copilot

An intelligent platform for **scientific publication search and analysis** with **optimized context
construction for Retrieval-Augmented Generation (RAG)**.

> Master's coursework: *"Development of an Intelligent System for Scientific Publication Search and
> Analysis with Optimized Context Construction Based on Retrieval-Augmented Generation."*

## Features

- **Discover**: search OpenAlex (and optionally Semantic Scholar) by title, keywords or topic, with
  filters, pagination, metadata, abstracts, DOIs, citation counts and open-access PDF links. Missing
  data is shown as missing, never invented.
- **Library**: saved publications, research collections, PDF upload and open-access import.
  Processing runs asynchronously, with status tracking, diagnostics and retry.
- **Analyze**: questions over a collection, answered with evidence-grounded citations (document,
  pages, excerpt). Without an LLM key the system runs a clearly labelled *extractive mode*. When the
  evidence is insufficient, it says so.
- **Optimization Lab**: compare context-selection strategies under a token budget: **Top-K, Budgeted
  Top-K, MMR** and the experimental **SA-BCRAG** (Scientific-Aware Budget-Constrained RAG). It
  inspects the selected chunks and per-step marginal gains, and runs experiments with persisted
  metrics.

## Architecture

| Component | Stack |
|---|---|
| Frontend `apps/web` | Next.js 16 (App Router), TypeScript strict, Tailwind v4, shadcn/ui, TanStack Query, React Hook Form + Zod, Recharts, lucide |
| Backend `backend` | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, httpx |
| AI / research | sentence-transformers (all-MiniLM-L6-v2, 384-d), NumPy, SciPy, scikit-learn, PyMuPDF; Anthropic or OpenAI-compatible LLMs; optional cross-encoder reranker |
| Data | PostgreSQL 17 + pgvector (HNSW) + full-text search |
| Jobs | Dramatiq + Redis (see the decision note in [docs/architecture.md](docs/architecture.md)) |

Documentation:
- [Architecture](docs/architecture.md): components, data flows, database design, API boundaries
- [Research methodology](docs/research-methodology.md): formal model, SA-BCRAG, baselines, hypotheses, metrics
- [Implementation plan](docs/implementation-plan.md): milestones, checklist, status
- [Experiments](experiments/README.md): reproducible evaluation workflow
- [CLAUDE.md](CLAUDE.md): development rules and commands

## Quick start (Docker)

Requirements: Docker with Compose v2. About 3 GB of disk is needed for the backend image, which
includes CPU-only PyTorch.

```bash
cp .env.example .env            # optionally add an LLM key (see below)
docker compose up -d --build    # db, redis, migrate, api, worker, web
```

| URL | |
|---|---|
| http://localhost:3000 | web application |
| http://localhost:8000/docs | OpenAPI (Swagger UI) |
| http://localhost:8000/ready | readiness (DB, pgvector, Redis) |

Host ports default to 5434 (Postgres), 6380 (Redis), 8000 (API) and 3000 (web). Change them in
`.env` if they are taken. The first document processed downloads the embedding model (~90 MB) into
the `appdata` volume.

### Enabling AI-generated answers

Without configuration, `LLM_PROVIDER=none`: answers are extractive (relevant passages with
citations, labelled as not AI-generated).

```env
# OpenAI (or any OpenAI-compatible server, e.g. Ollama / vLLM)
LLM_PROVIDER=openai-compatible
OPENAI_COMPATIBLE_BASE_URL=https://api.openai.com/v1
OPENAI_COMPATIBLE_API_KEY=sk-...
LLM_MODEL=<model id from your account>
LLM_INPUT_PRICE_PER_MTOK=<price>      # only for the estimated-cost metric
LLM_OUTPUT_PRICE_PER_MTOK=<price>

# or Anthropic
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
LLM_MODEL=claude-opus-5-5
```

Then run `docker compose up -d` to recreate `api` and `worker`.
`GET /api/v1/system/info` should report `"llm_configured": true`.

## Local development (without Docker for the apps)

```bash
docker compose up -d db redis

cd backend
uv sync --extra ml
cp ../.env.example .env
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
uv run dramatiq app.workers.tasks --processes 1 --threads 2 --queues documents experiments default

cd ../apps/web
npm install
npm run dev
```

## Testing & quality

```bash
cd backend
uv run pytest                    # unit + integration (integration needs `docker compose up -d db`)
uv run ruff check app tests && uv run ruff format --check app tests
uv run mypy

cd apps/web
npm run lint && npm run typecheck && npm run build

docker compose config -q
```

## Repository layout

```
apps/web/            Next.js frontend
backend/app/         FastAPI app: api, core, db, models, schemas, publications, collections,
                     documents, retrieval, rag, optimization, evaluation, workers, llm, embeddings
backend/alembic/     database migrations
backend/tests/       unit and integration tests
experiments/         datasets, experiment runner, statistics, results
docs/                architecture, methodology, implementation plan, OpenAPI export
infra/               infrastructure helpers (Postgres init)
```

## Research integrity

- Abstracts, DOIs and citation counts come only from providers; missing values stay empty.
- Every answer citation references a real ingested chunk, with page numbers and an excerpt.
- Metrics that need ground truth or an external judge are reported as **unavailable** with a reason.
- SA-BCRAG is an *experimental* algorithm. No claim of superiority is made without experimental
  evidence (see [research methodology](docs/research-methodology.md)).
