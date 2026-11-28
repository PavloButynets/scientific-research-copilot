# CLAUDE.md — Scientific Research Copilot

## Project context

Master's coursework (extensible into a thesis): *"Development of an Intelligent System for Scientific
Publication Search and Analysis with Optimized Context Construction Based on Retrieval-Augmented
Generation."* The system searches publications (OpenAlex, optionally Semantic Scholar), ingests
PDFs, answers questions with evidence-grounded citations, and compares RAG context-selection
algorithms. The research component is **SA-BCRAG** (`backend/app/optimization/sa_bcrag.py`), an
*experimental* budget-constrained, scientific-structure-aware selector. Read
`docs/research-methodology.md` and `docs/architecture.md` before changing core behaviour.

## Layout

```
apps/web/            Next.js (App Router, TS strict) — Dashboard, Discover, Library, Analyze, Lab
backend/app/
  api/v1/            thin FastAPI routers (Pydantic schemas in, schemas out)
  core/              config (env), logging, errors, http retry, token counter
  db/ models/        SQLAlchemy 2 async; migrations in backend/alembic/versions
  schemas/           API contracts — never return ORM entities
  publications/      provider abstraction (openalex.py primary, semantic_scholar.py optional)
  collections/ documents/  services; documents/pipeline.py = ingestion job
  retrieval/         hybrid pgvector + full-text, RRF, optional reranker
  rag/               ask pipeline, prompt, citations
  optimization/      PURE research module: base.py, top_k.py, budgeted_top_k.py, mmr.py, sa_bcrag.py
  evaluation/        metrics.py, runner.py (experiments)
  workers/           Dramatiq broker + actors
  llm/ embeddings/   pluggable providers
experiments/         datasets, run_experiment.py, analyze_results.py, results/ (exports)
docs/                architecture, research methodology, implementation plan, openapi.json
```

## Development rules

* **Never fabricate** abstracts, DOIs, citations, evaluation numbers or experimental results. Missing
  provider data stays `null`. Metrics that need ground truth or a judge are stored as
  `{"available": false, "reason": ...}` — never estimated.
* Every citation must reference a real `DocumentChunk`; the RAG layer must say "insufficient
  evidence" instead of answering without support. Extractive mode must be labelled as not
  AI-generated.
* `app/optimization` must stay free of DB/HTTP/framework imports (numpy only) so it is unit-testable
  and reproducible. New strategies: subclass `ContextStrategy`, implement `_select`, register in
  `registry.py`, add `param_specs`, and add them to the parametrized tests.
* Strategies must be deterministic (ties: relevance desc, chunk id asc) and must never exceed the
  budget — `ContextStrategy.run` enforces this via `validate_result`.
* Schema changes go through Alembic (`uv run alembic revision --autogenerate -m "..."`, review the
  file, then `uv run alembic check` must report no drift). Embedding dimension is fixed at 384;
  changing it requires a migration + re-embedding.
* Config only via environment variables (`app/core/config.py`, documented in `.env.example`). No
  secrets in code or commits.
* External HTTP: use `app/core/http.py` (timeouts + bounded retries); map provider errors to
  `AppError` subclasses so the API returns the standard error envelope.
* Docs must reflect the implementation: update `docs/implementation-plan.md` status when features land.
* Code and technical docs in English.

## Commands

```bash
# infrastructure
docker compose up -d db redis                 # Postgres+pgvector on :5434, Redis on :6380
docker compose up --build                     # full stack: db, redis, migrate, api, worker, web
docker compose config -q                      # validate compose file

# backend (from backend/, uses uv; Python 3.12)
uv sync --extra ml                            # install (sentence-transformers / torch CPU)
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
uv run dramatiq app.workers.tasks --processes 1 --threads 2 --queues documents experiments default
uv run pytest                                 # unit + integration (integration auto-skips without DB)
uv run pytest tests/unit                      # no external services needed
uv run pytest --cov                           # coverage (greenlet-aware config in pyproject)
uv run ruff check app tests && uv run ruff format --check app tests
uv run mypy                                   # typed core modules

# frontend (from apps/web/)
npm install
npm run dev                                   # http://localhost:3000
npm run lint && npm run typecheck && npm test && npm run build   # npm test = Vitest unit tests
npm run test:e2e                              # Playwright; boots isolated API :8100 + worker + web :3100
npm run gen:api                               # regenerate TS types from docs/api/openapi.json

# regenerate the OpenAPI export after API changes (from backend/)
uv run python -c "import json; from app.main import app; json.dump(app.openapi(), open('../docs/api/openapi.json','w'), indent=2)"
```

## Research reproducibility rules

1. Every reported number must come from a run directory of `python -m experiments` (protocol in
   `docs/experiment-protocol.md`) or a persisted `ExperimentRun`, never from ad-hoc scripts or manual
   edits. Confirmatory claims use the pre-registered `experiments/configs/main.json` on the `test` split;
   tuning, ablations and sensitivity use `dev` only.
2. Record with each result: collection id + document list, embedding model, chunk size/overlap,
   strategy parameters, budgets, dataset file + version, LLM model/effort (if answers were generated).
3. Compare strategies only on identical candidate pools (the runner and `/optimization/compare`
   retrieve once per query).
4. Report unavailable metrics as unavailable; report n, mean ± std and paired tests
   (`experiments/analyze_results.py`); do not claim SA-BCRAG is better without significant results.
5. The `hash` embedding provider is for tests only; never report results produced with it.
6. Demo (`is_demo`) and unreviewed datasets cannot support claims; the report marks such runs as not
   admissible. Experiment harness tests: `cd experiments && ../backend/.venv/bin/python -m pytest`.
