"""End-to-end API tests against a real PostgreSQL + pgvector database.

The worker step is executed in-process (calling the pipeline directly) so the full
upload -> process -> retrieve -> answer flow is verified without Redis.
"""

import uuid

import pytest
from httpx import AsyncClient

from app.db.session import get_sessionmaker
from app.documents.pipeline import process_document
from app.evaluation.runner import execute_run
from tests.pdf_factory import make_pdf

pytestmark = pytest.mark.integration


async def _process(doc_id: str) -> None:
    async with get_sessionmaker()() as db:
        await process_document(db, uuid.UUID(doc_id))


async def _collection_with_paper(client: AsyncClient) -> tuple[str, str]:
    r = await client.post("/api/v1/collections", json={"name": "RAG papers", "description": "test"})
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
    await _process(doc["id"])
    r = await client.get(f"/api/v1/documents/{doc['id']}")
    assert r.json()["status"] == "ready", r.json()
    assert r.json()["chunk_count"] > 0
    return cid, doc["id"]


async def test_health_and_ready(client: AsyncClient) -> None:
    assert (await client.get("/health")).json() == {"status": "ok"}
    r = await client.get("/ready")
    assert r.json()["database"] == "ok"
    assert r.json()["pgvector"].startswith("ok")


async def test_openapi_and_system(client: AsyncClient) -> None:
    assert (await client.get("/openapi.json")).status_code == 200
    info = (await client.get("/api/v1/system/info")).json()
    assert info["llm_configured"] is False
    assert set(info["strategies"]) == {"top_k", "budgeted_top_k", "mmr", "sa_bcrag"}


async def test_collection_crud_and_errors(client: AsyncClient) -> None:
    r = await client.post("/api/v1/collections", json={"name": ""})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    cid = (await client.post("/api/v1/collections", json={"name": "A"})).json()["id"]
    r = await client.patch(f"/api/v1/collections/{cid}", json={"name": "B"})
    assert r.json()["name"] == "B"
    assert len((await client.get("/api/v1/collections")).json()) == 1
    r = await client.get(f"/api/v1/collections/{uuid.uuid4()}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert (await client.delete(f"/api/v1/collections/{cid}")).status_code == 204


async def test_upload_validation(client: AsyncClient) -> None:
    r = await client.post("/api/v1/documents/upload", files={"file": ("x.pdf", b"<html>", "application/pdf")})
    assert r.status_code == 422
    r = await client.post("/api/v1/documents/upload", files={"file": ("x.txt", b"%PDF-1.4", "text/plain")})
    assert r.status_code == 422


async def test_failed_document_can_be_diagnosed_and_retried(client: AsyncClient) -> None:
    # A syntactically "PDF-looking" file that PyMuPDF cannot parse -> failed with diagnostics
    r = await client.post(
        "/api/v1/documents/upload", files={"file": ("broken.pdf", b"%PDF-1.4 broken", "application/pdf")}
    )
    doc_id = r.json()["id"]
    await _process(doc_id)
    doc = (await client.get(f"/api/v1/documents/{doc_id}")).json()
    assert doc["status"] == "failed" and doc["error_message"] and doc["attempts"] == 1
    r = await client.post(f"/api/v1/documents/{doc_id}/retry")
    assert r.status_code == 202 and r.json()["status"] == "pending"


async def test_end_to_end_extractive_rag(client: AsyncClient) -> None:
    cid, doc_id = await _collection_with_paper(client)
    detail = (await client.get(f"/api/v1/collections/{cid}")).json()
    assert detail["publication_count"] == 1 and detail["ready_document_count"] == 1

    # stored PDF can be downloaded and is exposed on the document and publication
    doc = (await client.get(f"/api/v1/documents/{doc_id}")).json()
    assert doc["has_file"] is True and "storage_path" not in doc
    pub = (await client.get(f"/api/v1/publications/{doc['publication_id']}")).json()
    assert pub["pdf_document_id"] == doc_id
    r = await client.get(f"/api/v1/documents/{doc_id}/file")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-")
    assert r.headers["content-disposition"].startswith("attachment;")
    assert 'filename="synthetic.pdf"' in r.headers["content-disposition"]
    r = await client.get(f"/api/v1/documents/{doc_id}/file", params={"inline": "true"})
    assert r.headers["content-disposition"].startswith("inline;")
    assert (await client.get(f"/api/v1/documents/{uuid.uuid4()}/file")).status_code == 404

    chunks = (await client.get(f"/api/v1/documents/{doc_id}/chunks")).json()["items"]
    assert {"methods", "results", "limitations"} <= {c["section"] for c in chunks}
    assert all(c["page_start"] >= 1 for c in chunks)

    sid = (await client.post("/api/v1/analysis/sessions", json={"collection_id": cid})).json()["id"]
    r = await client.post(
        f"/api/v1/analysis/sessions/{sid}/ask",
        json={"question": "What are the limitations of the evaluation?", "strategy": "sa_bcrag", "budget": 400},
    )
    assert r.status_code == 200, r.text
    answer = r.json()["answer"]
    assert answer["answer_mode"] == "extractive"
    assert "Extractive mode" in answer["content"]
    assert answer["context_tokens"] <= 400
    assert answer["citations"], "extractive answers must cite their passages"
    chunk_ids = {c["id"] for c in chunks}
    for c in answer["citations"]:
        assert c["document_id"] == doc_id and c["chunk_id"] in chunk_ids  # real ingested sources only
        assert c["page_start"] >= 1 and c["excerpt"]
    session = (await client.get(f"/api/v1/analysis/sessions/{sid}")).json()
    assert len(session["messages"]) == 2

    # re-processing the document replaces chunks but must keep historical citations (excerpts)
    await _process(doc_id)
    kept = (await client.get(f"/api/v1/analysis/sessions/{sid}")).json()["messages"][1]["citations"]
    assert len(kept) == len(answer["citations"])
    assert all(c["chunk_id"] is None and c["excerpt"] for c in kept)

    # generation explicitly requested without an LLM -> clear error, nothing fabricated
    r = await client.post(f"/api/v1/analysis/sessions/{sid}/ask", json={"question": "methods?", "mode": "generate"})
    assert r.status_code == 422


async def test_insufficient_evidence_for_empty_collection(client: AsyncClient) -> None:
    cid = (await client.post("/api/v1/collections", json={"name": "Empty"})).json()["id"]
    sid = (await client.post("/api/v1/analysis/sessions", json={"collection_id": cid})).json()["id"]
    r = await client.post(f"/api/v1/analysis/sessions/{sid}/ask", json={"question": "What is RAG?"})
    ans = r.json()["answer"]
    assert ans["answer_mode"] == "insufficient_evidence" and ans["citations"] == []


async def test_optimization_compare_respects_budget(client: AsyncClient) -> None:
    cid, _ = await _collection_with_paper(client)
    strategies = (await client.get("/api/v1/optimization/strategies")).json()
    assert {s["name"] for s in strategies} == {"top_k", "budgeted_top_k", "mmr", "sa_bcrag"}
    r = await client.post(
        "/api/v1/optimization/compare",
        json={"query": "results of the greedy optimizer", "collection_id": cid, "budget": 300},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["candidate_count"] > 0
    for res in body["results"]:
        assert res["metrics"]["context_tokens"] <= 300
        assert sum(s["token_count"] for s in res["selected"]) == res["metrics"]["context_tokens"]
    r = await client.post("/api/v1/optimization/run", json={"query": "xx", "strategy": "nope"})
    assert r.status_code == 422


async def test_experiment_run(client: AsyncClient) -> None:
    cid, _ = await _collection_with_paper(client)
    r = await client.post(
        "/api/v1/experiments",
        json={
            "name": "smoke",
            "collection_id": cid,
            "strategies": ["budgeted_top_k", "sa_bcrag"],
            "budgets": [200, 400],
            "dataset": [{"query": "What are the results?"}, {"query": "Which method is proposed?"}],
        },
    )
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    run = (await client.post(f"/api/v1/experiments/{eid}/runs")).json()
    assert run["status"] == "queued"
    async with get_sessionmaker()() as db:
        await execute_run(db, uuid.UUID(run["id"]))
    detail = (await client.get(f"/api/v1/experiments/runs/{run['id']}")).json()
    assert detail["status"] == "completed", detail["error_message"]
    assert len(detail["results"]) == 2 * 2 * 2
    for res in detail["results"]:
        assert res["context_tokens"] <= res["budget"]
        assert res["metrics"]["faithfulness"]["available"] is False
    rows = detail["summary"]["rows"]
    assert {(r["strategy"], r["budget"]) for r in rows} == {
        ("budgeted_top_k", 200),
        ("budgeted_top_k", 400),
        ("sa_bcrag", 200),
        ("sa_bcrag", 400),
    }
    assert "faithfulness" in detail["summary"]["unavailable_metrics"]
