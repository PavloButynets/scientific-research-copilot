# Backend — Scientific Research Copilot

FastAPI + SQLAlchemy 2 (async) + PostgreSQL/pgvector + Dramatiq. See the repository
[README](../README.md), [architecture](../docs/architecture.md) and
[research methodology](../docs/research-methodology.md).

```bash
uv sync --extra ml                      # Python 3.12, CPU-only torch for sentence-transformers
cp ../.env.example .env                 # adjust DATABASE_URL / REDIS_URL if needed
uv run alembic upgrade head
uv run uvicorn app.main:app --reload    # http://localhost:8000/docs
uv run dramatiq app.workers.tasks --processes 1 --threads 2 --queues documents experiments default
uv run pytest                           # integration tests need `docker compose up -d db`
```

The context-optimization research module lives in `app/optimization/` and has no database or web
dependencies; its tests are in `tests/unit/test_optimization.py`.
