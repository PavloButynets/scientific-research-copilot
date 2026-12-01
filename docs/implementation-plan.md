# Implementation Plan

Status legend: ✅ done and verified · 🟡 partial / foundation in place · ⬜ not started

## Milestones

| # | Milestone | Status | Verified by |
|---|---|---|---|
| M1 | Repository, architecture & research documentation | ✅ | `docs/` |
| M2 | Infrastructure: Docker Compose (db+pgvector, redis, migrate, api, worker, web), health checks, volumes | ✅ | `docker compose config -q`; full stack started, all services healthy |
| M3 | Database models + Alembic migrations (0001 initial, 0002 citation retention) | ✅ | upgrade/downgrade/upgrade, `alembic check` (no drift) |
| M4 | Backend foundation: config, logging, errors, health/readiness, OpenAPI, CORS | ✅ | integration tests, `/ready` |
| M5 | Publication search (OpenAlex primary, Semantic Scholar optional) + collections | ✅ | unit tests (mocked HTTP), live OpenAlex smoke test |
| M6 | Document pipeline: upload/URL import → PyMuPDF → sections → chunks → embeddings → pgvector; statuses, retry | ✅ | integration tests; 3 real open-access papers ingested by the containerized worker |
| M7 | RAG: hybrid retrieval (vector + FTS, RRF), optional reranker, optimization, prompt, LLM, citations, persistence | ✅ (generation needs an API key) | integration tests (extractive mode); mocked-HTTP unit tests for the OpenAI-compatible provider |
| M8 | Context optimization: common interface, Top-K, Budgeted Top-K, MMR, SA-BCRAG + diagnostics | ✅ | 125 unit tests in `test_optimization.py` (budget, determinism, edge cases, objective consistency) |
| M9 | Evaluation lab foundation: experiments, runs, results, metrics, summary, export & statistics scripts | ✅ | Lab UI runs + reproducible harness `python -m experiments` (frozen pools, quote-level gold, blinded LLM judge, cluster bootstrap, Holm, report/plots); 51 harness tests + DB integration test |
| M10 | Frontend: Dashboard, Discover, Library, Analyze, Optimization Lab | ✅ | `npm run lint/typecheck/build`; pages verified against the live API |
| M11 | Annotated evaluation dataset + full experimental study | ⬜ | — |
| M12 | Thesis extensions (see backlog) | ⬜ | — |

## Dependencies

```
M1 ─▶ M2 ─▶ M3 ─▶ M4 ─▶ M5 ─┐
                    └─▶ M6 ─┼─▶ M7 ─▶ M9 ─▶ M11 ─▶ M12
           M8 (independent) ┘           ▲
                         M10 ───────────┘ (UI for M5–M9)
```

M8 (optimization) has no dependency on the database or web stack and can be developed/tested in
isolation. M11 depends on a curated corpus (M6) and, for answer-level metrics, a configured LLM (M7)
and a judge (M9).

## Implementation checklist

### Infrastructure & quality
- [x] Monorepo layout (`apps/web`, `backend`, `experiments`, `docs`, `infra`)
- [x] Docker Compose with health checks, persistent volumes, dev bind mounts, one-shot migrations
- [x] `.env.example` covering all variables; `.gitignore`; no secrets committed
- [x] Ruff (lint + format), mypy (typed core modules), ESLint, TypeScript strict
- [x] pytest: unit + DB-backed integration tests (auto-skip without DB); RAG generation path tested with a fake LLM;
      backend line coverage 96% (`uv run pytest --cov`)
- [x] Frontend unit tests (Vitest + Testing Library): API client, formatting, citation rendering, query-cache updates
- [x] End-to-end tests (Playwright) against an isolated full stack (API + worker + web, `copilot_e2e` database)
- [x] GitHub Actions CI (backend lint/type/test+coverage with pgvector service, frontend lint/typecheck/unit/build,
      E2E with Postgres + Redis services, compose validation)
- [x] Structured logging (structlog), consistent error envelope
- [x] Shared-password authentication (`APP_PASSWORD`, signed HttpOnly session cookie, login gate in the web UI)
- [ ] Multi-user accounts / per-user libraries

### Publications & collections
- [x] OpenAlex search: keywords/title/topic, pagination, year range, open-access filter, sorting
- [x] Metadata: authors, year, venue, DOI, citation count, abstract (reconstructed, never invented), OA PDF link
- [x] Provider abstraction + Semantic Scholar provider
- [x] Timeouts, retries with backoff, 429 → `rate_limited`, 5xx → `external_service_error`
- [x] Save (idempotent upsert), library listing/search, collections CRUD + membership

### Documents
- [x] PDF upload validation (extension, content type, magic bytes, size limit)
- [x] Open-access PDF import (streamed, size-capped, PDF check)
- [x] PyMuPDF extraction with page numbers, heading-based section labelling, control-char cleanup,
      span-gap word separation
- [x] Section-aware chunking (configurable size/overlap)
- [x] Embeddings (sentence-transformers, 384-d) stored in pgvector (HNSW cosine)
- [x] Async processing (Dramatiq), statuses, error messages, attempts, retry endpoint
- [ ] OCR for scanned PDFs
- [ ] GROBID-based structure extraction (better sections, references, tables)

### RAG
- [x] Hybrid retrieval (pgvector + PostgreSQL FTS) with weighted RRF
- [x] Optional cross-encoder reranker
- [x] Strategy-based context optimization under a hard token budget
- [x] Grounded prompt with numbered sources; INSUFFICIENT_EVIDENCE protocol
- [x] LLM providers: Anthropic (official SDK), OpenAI / OpenAI-compatible (HTTP), none → extractive mode
- [x] Citation attribution & validation (`[n]` markers ↔ provided sources), persistence, page numbers + excerpts
- [x] Citations survive document re-processing (chunk FK `SET NULL`)
- [ ] Streaming responses
- [ ] Multi-turn conversational context (follow-up questions use history)

### Optimization & evaluation
- [x] `ContextStrategy` interface; Top-K, Budgeted Top-K, MMR, SA-BCRAG
- [x] Strict budget validation, determinism, selection/rejection diagnostics
- [x] Optimization Lab endpoints (`run`, `compare` on identical candidate pools)
- [x] Experiments: grid definition, async runs, per-cell results, summary (mean/std), unavailable-metric reporting
- [x] Metrics: tokens, utilization, redundancy, pool coverage, evidence recall (GT), latency, citation validity,
      token-F1 (GT), estimated cost
- [x] Export (`run_experiment.py`) and paired statistics (`analyze_results.py`, Wilcoxon + Holm)
- [x] Experiment harness (`experiments/`, `docs/experiment-protocol.md`): dataset schema + validation,
      cluster-based dev/test split, frozen candidate pools, context/answer/citation/efficiency metrics,
      blinded LLM judge with repeats, manual evaluation import, paired statistics, report + plots, resume
- [x] Ablation and sensitivity configs (`configs/ablation.json`, `configs/sensitivity-dev.json`)
- [x] SA-BCRAG v2 (`sa_bcrag_v2`): relevance floor, budget filling, cost exponent tuned on dev (`configs/v2-tuning-dev.json`, `configs/main-v2.json`)
- [ ] Full evaluation with a judge LLM (needs an API key; implemented, not yet run)
- [ ] Human-reviewed dataset (≥ 90 test questions for 80 % power at d_z = 0.3); pilot of 17 AI-drafted
      questions exists but is unreviewed

### Frontend
- [x] Layout & navigation, responsive, loading/empty/error states
- [x] Dashboard, Discover, Library (publications, collections, documents + polling + retry + chunk viewer)
- [x] Analyze (sessions, chat, answer-mode badges, clickable citations, diagnostics)
- [x] Optimization Lab (dynamic parameter controls, comparison charts, context inspector, experiments & run charts)
- [x] Typed API client generated from OpenAPI

## Current completion status (initial setup)

The initial project setup's definition of done is met: the stack runs in Docker Compose, migrations
apply, OpenAlex search returns real publications, collections can be created and populated, PDFs
are processed asynchronously into pgvector, the RAG workflow answers with real citations (extractive
mode without a key; generation with a configured LLM), and the four context-optimization strategies
are implemented and tested.

**No experimental conclusions have been drawn yet.** Context-only smoke runs of the harness on the
synthetic demo dataset and on the unreviewed 17-question pilot (3 RAG papers) validated the pipeline;
their numbers are not results (the reports mark them as not admissible).

## Backlog / next steps (thesis track)

1. Curate a corpus (30–50 open-access papers on one topic) and annotate an evaluation dataset.
2. Wire Ragas (faithfulness, answer correctness, context precision/recall) with a judge LLM.
3. Run the full grid + ablations; report paired statistics.
4. Learn SA-BCRAG coefficients (e.g. grid search / Bayesian optimization on a dev split) instead of
   hand-set defaults; compare to a learned reranker.
5. Replace the regex token counter with the target LLM tokenizer for absolute budget accuracy.
6. Scientific embedding model (e.g. SPECTER2 / domain models) via a dimension migration.
7. Methodology/finding comparison views across papers (structured extraction).
8. Authentication and per-user libraries.
