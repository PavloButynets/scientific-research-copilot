"""Shared helpers for integration tests (real PostgreSQL + pgvector, in-process worker steps)."""

from __future__ import annotations

import uuid

from httpx import AsyncClient

from app.db.session import get_sessionmaker
from app.documents.pipeline import process_document
from app.evaluation.runner import execute_run
from app.llm.base import LLMError, LLMProvider, LLMResponse
from tests.pdf_factory import make_pdf


async def process(doc_id: str) -> None:
    """Run the ingestion job in-process (what the Dramatiq worker would do)."""
    async with get_sessionmaker()() as db:
        await process_document(db, uuid.UUID(doc_id))


async def run_experiment(run_id: str) -> None:
    async with get_sessionmaker()() as db:
        await execute_run(db, uuid.UUID(run_id))


async def collection_with_paper(client: AsyncClient, name: str = "RAG papers") -> tuple[str, str]:
    """Create a collection with one processed synthetic paper. Returns (collection_id, document_id)."""
    r = await client.post("/api/v1/collections", json={"name": name, "description": "test"})
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    r = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("synthetic.pdf", make_pdf(), "application/pdf")},
        data={"collection_id": cid, "title": "Synthetic budgeted RAG paper"},
    )
    assert r.status_code == 202, r.text
    doc = r.json()
    assert doc["status"] == "pending"
    await process(doc["id"])
    r = await client.get(f"/api/v1/documents/{doc['id']}")
    assert r.json()["status"] == "ready", r.json()
    assert r.json()["chunk_count"] > 0
    return cid, doc["id"]


class FakeLLM(LLMProvider):
    """Deterministic stand-in for an LLM provider; records every prompt it receives."""

    name = "fake"

    def __init__(self, text: str = "Answer [1].", error: Exception | None = None) -> None:
        self.model = "fake-model-1"
        self.text = text
        self.error = error
        self.calls: list[tuple[str, str]] = []

    async def generate(self, system: str, user: str) -> LLMResponse:
        self.calls.append((system, user))
        if self.error is not None:
            raise self.error
        return LLMResponse(text=self.text, model=self.model, input_tokens=100, output_tokens=20, stop_reason="end_turn")


__all__ = ["FakeLLM", "LLMError", "collection_with_paper", "process", "run_experiment"]
