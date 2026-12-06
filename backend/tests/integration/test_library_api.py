"""Library workflows: provider search -> save -> collections -> documents -> sessions/experiments.

External publication providers are replaced by an in-memory fake (their HTTP behaviour is
unit-tested with respx); PDF downloads are mocked with respx around the in-process worker step.
"""

from __future__ import annotations

import uuid

import httpx
import pytest
import respx
from httpx import AsyncClient

from app.core.errors import RateLimitedError
from app.publications.base import PublicationProvider
from app.publications.types import AuthorRecord, PublicationRecord, SearchFilters, SearchPage
from tests.integration.helpers import collection_with_paper, process
from tests.pdf_factory import make_pdf

pytestmark = pytest.mark.integration

PDF_URL = "https://papers.example.org/oa/w1.pdf"


def _record(ext_id: str, *, pdf: str | None = PDF_URL, title: str = "Budgeted context selection") -> PublicationRecord:
    return PublicationRecord(
        source="openalex",
        external_id=ext_id,
        title=title,
        abstract="We study context selection under a token budget.",
        doi=f"10.1234/{ext_id.lower()}",
        publication_year=2024,
        venue="Journal of Tests",
        citation_count=3,
        landing_page_url=f"https://example.org/{ext_id}",
        open_access_pdf_url=pdf,
        is_open_access=pdf is not None,
        authors=[AuthorRecord(external_id="A1", display_name="Ada Lovelace"), AuthorRecord("A2", "Alan Turing")],
        concepts=["Information retrieval"],
    )


class FakeProvider(PublicationProvider):
    name = "openalex"

    def __init__(self, records: dict[str, PublicationRecord], error: Exception | None = None) -> None:
        self.records = records
        self.error = error
        self.searches: list[tuple[str, int, int, SearchFilters]] = []

    async def search(self, query: str, page: int, per_page: int, filters: SearchFilters) -> SearchPage:
        if self.error:
            raise self.error
        self.searches.append((query, page, per_page, filters))
        return SearchPage(list(self.records.values()), len(self.records), page, per_page, self.name)

    async def get(self, external_id: str) -> PublicationRecord:
        if self.error:
            raise self.error
        return self.records[external_id]


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    fake = FakeProvider({"W1": _record("W1"), "W2": _record("W2", pdf=None, title="Closed paper")})
    monkeypatch.setattr("app.api.v1.publications.get_provider", lambda name: fake)
    return fake


async def test_search_save_is_idempotent_and_marks_saved(client: AsyncClient, provider: FakeProvider) -> None:
    r = await client.get(
        "/api/v1/publications/search",
        params={"q": "rag", "year_from": 2020, "year_to": 2024, "open_access": True, "sort": "cited_by_count"},
    )
    assert r.status_code == 200, r.text
    assert [i["saved_id"] for i in r.json()["items"]] == [None, None]
    _, page, per_page, flt = provider.searches[-1]
    assert (page, per_page) == (1, 10)
    assert flt == SearchFilters(2020, 2024, True, "cited_by_count")

    first = await client.post("/api/v1/publications", json={"provider": "openalex", "external_id": "W1"})
    assert first.status_code == 201, first.text
    again = await client.post("/api/v1/publications", json={"provider": "openalex", "external_id": "W1"})
    assert again.json()["id"] == first.json()["id"]
    assert [a["display_name"] for a in again.json()["authors"]] == ["Ada Lovelace", "Alan Turing"]

    items = (await client.get("/api/v1/publications/search", params={"q": "rag"})).json()["items"]
    assert items[0]["saved_id"] == first.json()["id"] and items[1]["saved_id"] is None
    assert (await client.get("/api/v1/publications")).json()["total"] == 1

    details = (await client.get("/api/v1/publications/external/openalex/W1")).json()
    assert details["saved_id"] == first.json()["id"] and details["doi"] == "10.1234/w1"


async def test_search_validation_and_provider_errors(client: AsyncClient, provider: FakeProvider) -> None:
    r = await client.get("/api/v1/publications/search", params={"q": "rag", "year_from": 2024, "year_to": 2020})
    assert r.status_code == 422 and "year_from" in r.json()["error"]["message"]
    assert (await client.get("/api/v1/publications/search", params={"q": "r"})).status_code == 422
    r = await client.get("/api/v1/publications/search", params={"q": "rag", "provider": "scholar"})
    assert r.status_code == 422

    provider.error = RateLimitedError("OpenAlex rate limit reached - retry in 30s.", details={"retry_after_s": 30})
    r = await client.get("/api/v1/publications/search", params={"q": "rag"})
    assert r.status_code == 429
    assert r.json()["error"] == {
        "code": "rate_limited",
        "message": "OpenAlex rate limit reached - retry in 30s.",
        "details": {"retry_after_s": 30},
    }


async def test_save_with_ingest_but_no_pdf_rolls_back(client: AsyncClient, provider: FakeProvider) -> None:
    cid = (await client.post("/api/v1/collections", json={"name": "C"})).json()["id"]
    r = await client.post(
        "/api/v1/publications",
        json={"provider": "openalex", "external_id": "W2", "collection_id": cid, "ingest_pdf": True},
    )
    assert r.status_code == 422 and "open-access PDF" in r.json()["error"]["message"]
    assert (await client.get("/api/v1/publications")).json()["total"] == 0
    assert (await client.get(f"/api/v1/collections/{cid}")).json()["publication_count"] == 0


async def test_save_into_collection_and_ingest_open_access_pdf(client: AsyncClient, provider: FakeProvider) -> None:
    cid = (await client.post("/api/v1/collections", json={"name": "OA"})).json()["id"]
    pub = (
        await client.post(
            "/api/v1/publications",
            json={"provider": "openalex", "external_id": "W1", "collection_id": cid, "ingest_pdf": True},
        )
    ).json()
    assert pub["collection_ids"] == [cid] and pub["document_count"] == 1

    docs = (await client.get("/api/v1/documents", params={"publication_id": pub["id"]})).json()["items"]
    assert len(docs) == 1 and docs[0]["source_url"] == PDF_URL and docs[0]["status"] == "pending"
    # re-requesting ingestion of the same URL reuses the pending document
    r = await client.post(f"/api/v1/publications/{pub['id']}/ingest")
    assert r.status_code == 202 and r.json()["id"] == docs[0]["id"]

    with respx.mock(assert_all_called=True) as mock:
        mock.get(PDF_URL).mock(return_value=httpx.Response(200, content=make_pdf()))
        await process(docs[0]["id"])
    doc = (await client.get(f"/api/v1/documents/{docs[0]['id']}")).json()
    assert doc["status"] == "ready" and doc["chunk_count"] > 0 and doc["has_file"]

    pub = (await client.get(f"/api/v1/publications/{pub['id']}")).json()
    assert pub["ready_document_count"] == 1 and pub["pdf_document_id"] == doc["id"]
    detail = (await client.get(f"/api/v1/collections/{cid}")).json()
    assert detail["ready_document_count"] == 1 and detail["publications"][0]["id"] == pub["id"]


async def test_ingest_without_pdf_link_is_rejected(client: AsyncClient, provider: FakeProvider) -> None:
    pub = (await client.post("/api/v1/publications", json={"provider": "openalex", "external_id": "W2"})).json()
    r = await client.post(f"/api/v1/publications/{pub['id']}/ingest")
    assert r.status_code == 422 and "upload the PDF" in r.json()["error"]["message"]


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(404), "HTTP 404"),
        (httpx.Response(200, html="<html>paywall</html>"), "did not return a PDF"),
    ],
)
async def test_url_import_failures_are_diagnosable(client: AsyncClient, response: httpx.Response, message: str) -> None:
    r = await client.post("/api/v1/documents/import-url", json={"url": PDF_URL, "title": "Remote"})
    assert r.status_code == 202, r.text
    with respx.mock as mock:
        mock.get(PDF_URL).mock(return_value=response)
        await process(r.json()["id"])
    doc = (await client.get(f"/api/v1/documents/{r.json()['id']}")).json()
    assert doc["status"] == "failed" and message in doc["error_message"]
    failed = (await client.get("/api/v1/documents", params={"status": "failed"})).json()
    assert [d["id"] for d in failed["items"]] == [doc["id"]]


async def test_url_import_rejects_non_http(client: AsyncClient) -> None:
    r = await client.post("/api/v1/documents/import-url", json={"url": "ftp://example.org/a.pdf"})
    assert r.status_code == 422


async def test_library_filter_and_delete(client: AsyncClient, provider: FakeProvider) -> None:
    w1 = (await client.post("/api/v1/publications", json={"provider": "openalex", "external_id": "W1"})).json()
    await client.post("/api/v1/publications", json={"provider": "openalex", "external_id": "W2"})
    page = (await client.get("/api/v1/publications", params={"q": "closed"})).json()
    assert page["total"] == 1 and page["items"][0]["title"] == "Closed paper"
    page = (await client.get("/api/v1/publications", params={"per_page": 1, "page": 2})).json()
    assert page["total"] == 2 and len(page["items"]) == 1
    assert (await client.delete(f"/api/v1/publications/{w1['id']}")).status_code == 204
    assert (await client.get(f"/api/v1/publications/{w1['id']}")).status_code == 404
    assert (await client.delete(f"/api/v1/publications/{w1['id']}")).status_code == 404


async def test_collection_membership(client: AsyncClient, provider: FakeProvider) -> None:
    pub = (await client.post("/api/v1/publications", json={"provider": "openalex", "external_id": "W1"})).json()
    cid = (await client.post("/api/v1/collections", json={"name": "C"})).json()["id"]
    url = f"/api/v1/collections/{cid}/publications"

    r = await client.post(url, json={"publication_id": pub["id"], "note": "key paper"})
    assert r.status_code == 201 and r.json()["publication_count"] == 1
    r = await client.post(url, json={"publication_id": pub["id"]})  # idempotent
    assert r.status_code == 201 and r.json()["publication_count"] == 1
    filtered = (await client.get("/api/v1/publications", params={"collection_id": cid})).json()
    assert [p["id"] for p in filtered["items"]] == [pub["id"]]

    assert (await client.post(url, json={"publication_id": str(uuid.uuid4())})).status_code == 404
    r = await client.post(f"/api/v1/collections/{uuid.uuid4()}/publications", json={"publication_id": pub["id"]})
    assert r.status_code == 404

    assert (await client.delete(f"{url}/{pub['id']}")).status_code == 204
    assert (await client.delete(f"{url}/{pub['id']}")).status_code == 404
    # removing from a collection does not delete the publication
    assert (await client.get(f"/api/v1/publications/{pub['id']}")).status_code == 200


async def test_adding_to_collection_moves_it_to_the_top(client: AsyncClient, provider: FakeProvider) -> None:
    pub = (await client.post("/api/v1/publications", json={"provider": "openalex", "external_id": "W1"})).json()
    older = (await client.post("/api/v1/collections", json={"name": "older"})).json()["id"]
    await client.post("/api/v1/collections", json={"name": "newer"})
    await client.post(f"/api/v1/collections/{older}/publications", json={"publication_id": pub["id"]})
    names = [c["name"] for c in (await client.get("/api/v1/collections")).json()]
    assert names == ["older", "newer"]


async def test_upload_deduplicates_and_validates(client: AsyncClient) -> None:
    cid = (await client.post("/api/v1/collections", json={"name": "C"})).json()["id"]
    pdf = make_pdf()
    a = await client.post("/api/v1/documents/upload", files={"file": ("p.pdf", pdf, "application/pdf")})
    b = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("p.pdf", pdf, "application/pdf")},
        data={"collection_id": cid},
    )
    assert a.status_code == b.status_code == 202 and a.json()["id"] == b.json()["id"]
    # the re-upload still attaches the existing paper to the requested collection
    assert (await client.get(f"/api/v1/collections/{cid}")).json()["publication_count"] == 1

    r = await client.post("/api/v1/documents/upload", files={"file": ("e.pdf", b"", "application/pdf")})
    assert r.status_code == 422 and "empty" in r.json()["error"]["message"]
    r = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("p.pdf", pdf, "application/pdf")},
        data={"collection_id": str(uuid.uuid4())},
    )
    assert r.status_code == 404
    r = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("p.pdf", pdf, "application/pdf")},
        data={"publication_id": str(uuid.uuid4())},
    )
    assert r.status_code == 404


async def test_document_retry_rules_and_delete(client: AsyncClient) -> None:
    r = await client.post("/api/v1/documents/upload", files={"file": ("p.pdf", make_pdf(), "application/pdf")})
    doc_id = r.json()["id"]
    r = await client.post(f"/api/v1/documents/{doc_id}/retry")
    assert r.status_code == 422 and "pending" in r.json()["error"]["message"]
    await process(doc_id)
    assert (await client.post(f"/api/v1/documents/{doc_id}/retry")).status_code == 202  # ready -> re-process
    assert (await client.delete(f"/api/v1/documents/{doc_id}")).status_code == 204
    assert (await client.get(f"/api/v1/documents/{doc_id}/chunks")).status_code == 404
    assert (await client.post(f"/api/v1/documents/{uuid.uuid4()}/retry")).status_code == 404


async def test_chunk_pagination(client: AsyncClient) -> None:
    _, doc_id = await collection_with_paper(client)
    full = (await client.get(f"/api/v1/documents/{doc_id}/chunks")).json()
    assert full["total"] == len(full["items"]) >= 2
    second = (await client.get(f"/api/v1/documents/{doc_id}/chunks", params={"per_page": 1, "page": 2})).json()
    assert second["items"][0]["id"] == full["items"][1]["id"]
    assert [c["ordinal"] for c in full["items"]] == sorted(c["ordinal"] for c in full["items"])


async def test_sessions_lifecycle(client: AsyncClient) -> None:
    cid, _ = await collection_with_paper(client)
    other = (await client.post("/api/v1/collections", json={"name": "other"})).json()["id"]
    sid = (await client.post("/api/v1/analysis/sessions", json={"collection_id": cid})).json()["id"]
    await client.post("/api/v1/analysis/sessions", json={"collection_id": other, "title": "Other"})
    await client.post(f"/api/v1/analysis/sessions/{sid}/ask", json={"question": "What method is proposed?"})

    sessions = (await client.get("/api/v1/analysis/sessions", params={"collection_id": cid})).json()
    assert [(s["id"], s["message_count"]) for s in sessions] == [(sid, 2)]
    assert len((await client.get("/api/v1/analysis/sessions")).json()) == 2

    r = await client.post("/api/v1/analysis/sessions", json={"collection_id": str(uuid.uuid4())})
    assert r.status_code == 404
    r = await client.post(f"/api/v1/analysis/sessions/{uuid.uuid4()}/ask", json={"question": "Anything?"})
    assert r.status_code == 404
    r = await client.post(f"/api/v1/analysis/sessions/{sid}/ask", json={"question": "x", "strategy": "nope"})
    assert r.status_code == 422

    assert (await client.delete(f"/api/v1/analysis/sessions/{sid}")).status_code == 204
    assert (await client.get(f"/api/v1/analysis/sessions/{sid}")).status_code == 404
    assert (await client.delete(f"/api/v1/analysis/sessions/{sid}")).status_code == 404


async def test_experiment_validation_and_lifecycle(client: AsyncClient) -> None:
    base = {"name": "e", "strategies": ["top_k"], "budgets": [200], "dataset": [{"query": "What is it?"}]}
    r = await client.post("/api/v1/experiments", json={**base, "strategies": ["nope"]})
    assert r.status_code == 422 and r.json()["error"]["details"]["available"]
    assert (await client.post("/api/v1/experiments", json={**base, "budgets": [0]})).status_code == 422
    assert (await client.post("/api/v1/experiments", json={**base, "dataset": []})).status_code == 422
    r = await client.post("/api/v1/experiments", json={**base, "collection_id": str(uuid.uuid4())})
    assert r.status_code == 404

    exp = (
        await client.post(
            "/api/v1/experiments", json={**base, "strategies": ["mmr", "mmr"], "budgets": [400, 200, 400]}
        )
    ).json()
    assert exp["strategies"] == ["mmr"] and exp["budgets"] == [200, 400] and exp["run_count"] == 0

    run = (await client.post(f"/api/v1/experiments/{exp['id']}/runs")).json()
    assert run["status"] == "queued"
    listed = (await client.get("/api/v1/experiments")).json()
    assert listed[0]["run_count"] == 1 and listed[0]["last_run_status"] == "queued"
    assert [r["id"] for r in (await client.get(f"/api/v1/experiments/{exp['id']}/runs")).json()] == [run["id"]]

    assert (await client.delete(f"/api/v1/experiments/{exp['id']}")).status_code == 204
    assert (await client.get(f"/api/v1/experiments/{exp['id']}")).status_code == 404
    assert (await client.get(f"/api/v1/experiments/runs/{run['id']}")).status_code == 404


async def test_experiment_on_empty_collection_fails_with_reason(client: AsyncClient) -> None:
    from tests.integration.helpers import run_experiment

    cid = (await client.post("/api/v1/collections", json={"name": "empty"})).json()["id"]
    eid = (
        await client.post(
            "/api/v1/experiments",
            json={
                "name": "e",
                "collection_id": cid,
                "strategies": ["top_k"],
                "budgets": [200],
                "dataset": [{"query": "What is it?"}],
            },
        )
    ).json()["id"]
    run = (await client.post(f"/api/v1/experiments/{eid}/runs")).json()
    await run_experiment(run["id"])
    detail = (await client.get(f"/api/v1/experiments/runs/{run['id']}")).json()
    assert detail["status"] == "failed" and "no processed" in detail["error_message"]


async def test_dashboard_stats(client: AsyncClient) -> None:
    await collection_with_paper(client)
    await client.post("/api/v1/documents/upload", files={"file": ("b.pdf", b"%PDF-1.4 broken", "application/pdf")})
    stats = (await client.get("/api/v1/system/stats")).json()
    assert stats["collections"] == 1 and stats["publications"] == 2
    assert stats["documents"] == 2 and stats["documents_ready"] == 1 and stats["documents_processing"] == 1
    assert stats["chunks"] > 0 and stats["answers"] == 0 and stats["experiments"] == 0
