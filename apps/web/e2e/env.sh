#!/usr/bin/env bash
# Shared environment for the isolated E2E backend (API + worker).
# Uses its own database (copilot_e2e) and Redis DB 1 so it never touches development data.
# EMBEDDING_PROVIDER=hash is for tests only - E2E checks UI flows, not retrieval quality.
set -euo pipefail
E2E_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export BACKEND_DIR="$E2E_DIR/../../../backend"
export ARTIFACTS_DIR="$E2E_DIR/.artifacts"
mkdir -p "$ARTIFACTS_DIR/storage"

PG_PORT="${POSTGRES_HOST_PORT:-5434}"
REDIS_PORT="${REDIS_HOST_PORT:-6380}"
export E2E_DB_NAME="${E2E_DB_NAME:-copilot_e2e}"
export E2E_ADMIN_URL="postgresql://copilot:copilot@localhost:${PG_PORT}/copilot"

export ENVIRONMENT=development
export LOG_LEVEL=WARNING
export DATABASE_URL="postgresql+asyncpg://copilot:copilot@localhost:${PG_PORT}/${E2E_DB_NAME}"
export REDIS_URL="redis://localhost:${REDIS_PORT}/1"
export STORAGE_DIR="$ARTIFACTS_DIR/storage"
export CORS_ORIGINS="http://localhost:${E2E_WEB_PORT:-3100}"
export EMBEDDING_PROVIDER=hash
export LLM_PROVIDER=none
export RERANKER_ENABLED=false
export MIN_EVIDENCE_SIMILARITY=0.05
export CHUNK_SIZE_TOKENS=120
export CHUNK_OVERLAP_TOKENS=20
# never inherit LLM gateway settings from the developer shell
unset ANTHROPIC_BASE_URL ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_CUSTOM_HEADERS OPENAI_BASE_URL OPENAI_API_KEY
