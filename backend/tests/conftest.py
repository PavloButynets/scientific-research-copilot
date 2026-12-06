"""Test configuration.

Unit tests need nothing external. Integration tests (marked ``integration``) need the
PostgreSQL+pgvector container from docker-compose (host port 5434 by default); they
are skipped automatically when it is unreachable.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

TEST_DB = os.environ.get("TEST_DATABASE_NAME", "copilot_test")
PG_HOST = os.environ.get("TEST_PG_HOST", "localhost")
PG_PORT = os.environ.get("TEST_PG_PORT", "5434")
ADMIN_URL = f"postgresql://copilot:copilot@{PG_HOST}:{PG_PORT}/copilot"

os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": f"postgresql+asyncpg://copilot:copilot@{PG_HOST}:{PG_PORT}/{TEST_DB}",
        "EMBEDDING_PROVIDER": "hash",
        "LLM_PROVIDER": "none",
        "RERANKER_ENABLED": "false",
        "MIN_EVIDENCE_SIMILARITY": "0.05",
        "STORAGE_DIR": tempfile.mkdtemp(prefix="copilot-test-"),
        "CHUNK_SIZE_TOKENS": "120",
        "CHUNK_OVERLAP_TOKENS": "20",
    }
)
# Keep tests hermetic: SDKs read these from the developer's shell (e.g. a local LLM gateway),
# which would route mocked calls to a real endpoint.
for _var in (
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_CUSTOM_HEADERS",
    "OPENAI_BASE_URL",
    "OPENAI_API_KEY",
):
    os.environ.pop(_var, None)

import pytest  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]


def _db_available() -> bool:
    import asyncio

    import asyncpg

    async def check() -> bool:
        try:
            conn = await asyncpg.connect(ADMIN_URL, timeout=3)
        except Exception:
            return False
        try:
            exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB)
            if not exists:
                await conn.execute(f'CREATE DATABASE "{TEST_DB}"')
        finally:
            await conn.close()
        return True

    return asyncio.run(check())


@pytest.fixture(scope="session")
def migrated_db() -> None:
    if not _db_available():
        pytest.skip("PostgreSQL test database not reachable (start: docker compose up -d db)")
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        env=os.environ.copy(),
        check=True,
        capture_output=True,
    )
