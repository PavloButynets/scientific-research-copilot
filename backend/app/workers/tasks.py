"""Background actors. Each actor runs its async job in a fresh event loop with its own engine."""

from __future__ import annotations

import asyncio
import uuid

import dramatiq

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.workers.broker import broker  # noqa: F401  (registers the broker before actors)

log = get_logger(__name__)
_settings = get_settings()
configure_logging(_settings.log_level, _settings.log_json)


@dramatiq.actor(queue_name="documents", max_retries=0, time_limit=30 * 60 * 1000)
def process_document_actor(document_id: str) -> None:
    from app.db.session import worker_session
    from app.documents.pipeline import process_document

    async def _run() -> None:
        async with worker_session() as db:
            await process_document(db, uuid.UUID(document_id))

    asyncio.run(_run())


@dramatiq.actor(queue_name="experiments", max_retries=0, time_limit=6 * 60 * 60 * 1000)
def run_experiment_actor(run_id: str) -> None:
    from app.db.session import worker_session
    from app.evaluation.runner import execute_run

    async def _run() -> None:
        async with worker_session() as db:
            await execute_run(db, uuid.UUID(run_id))

    asyncio.run(_run())


@dramatiq.actor(queue_name="default", max_retries=0)
def ping_actor() -> None:
    log.info("worker_ping")


def enqueue_document(document_id: uuid.UUID) -> None:
    process_document_actor.send(str(document_id))


def enqueue_experiment(run_id: uuid.UUID) -> None:
    run_experiment_actor.send(str(run_id))
