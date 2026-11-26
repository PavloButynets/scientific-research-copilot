#!/usr/bin/env bash
# Reset the E2E database, apply migrations, write the PDF fixture and serve the API.
source "$(dirname "$0")/env.sh"
cd "$BACKEND_DIR"
uv run python - <<'PY'
import asyncio, os
import asyncpg

async def main() -> None:
    conn = await asyncpg.connect(os.environ["E2E_ADMIN_URL"], timeout=5)
    name = os.environ["E2E_DB_NAME"]
    await conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    await conn.execute(f'CREATE DATABASE "{name}"')
    await conn.close()

asyncio.run(main())
PY
uv run python -c "import redis, os; redis.Redis.from_url(os.environ['REDIS_URL']).flushdb()"
uv run alembic upgrade head
uv run python -c "
import os
from tests.pdf_factory import make_pdf
open(os.path.join(os.environ['ARTIFACTS_DIR'], 'synthetic-paper.pdf'), 'wb').write(make_pdf())
"
exec uv run uvicorn app.main:app --port "${E2E_API_PORT:-8100}"
