#!/usr/bin/env bash
# Dramatiq worker for the E2E backend (processes uploads and experiment runs).
source "$(dirname "$0")/env.sh"
cd "$BACKEND_DIR"
exec uv run dramatiq app.workers.tasks --processes 1 --threads 2 --queues documents experiments default
