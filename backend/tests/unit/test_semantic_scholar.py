import httpx
import pytest
import respx

from app.core.config import get_settings
from app.core.errors import ExternalServiceError, NotFoundError, RateLimitedError
from app.publications.base import get_provider
from app.publications.semantic_scholar import SemanticScholarProvider, parse_paper
from app.publications.types import SearchFilters

BASE = "https://api.semanticscholar.org/graph/v1"
PAPER = {
    "paperId": "abc123",
    "title": "Dense Retrieval",
    "abstract": "We study dense retrieval.",
    "year": 2021,
    "venue": "ACL",
    "citationCount": 42,
    "externalIds": {"DOI": "10.18653/V1/X"},
    "url": "https://www.semanticscholar.org/paper/abc123",
    "openAccessPdf": {"url": "https://aclanthology.org/x.pdf"},
    "isOpenAccess": True,
    "authors": [{"authorId": "1", "name": "Ada"}, {"authorId": None, "name": "Bob"}, {"authorId": "3"}],
    "fieldsOfStudy": ["Computer Science"],
}


def test_parse_paper() -> None:
    rec = parse_paper(PAPER)
    assert rec.source == "semantic_scholar" and rec.external_id == "abc123"
    assert rec.doi == "10.18653/v1/x"
    assert rec.open_access_pdf_url == "https://aclanthology.org/x.pdf"
    # authors without a name are dropped; a missing id falls back to the name
    assert [(a.external_id, a.display_name) for a in rec.authors] == [("1", "Ada"), ("Bob", "Bob")]
    assert rec.concepts == ["Computer Science"]


def test_parse_paper_missing_fields_stay_null() -> None:
    rec = parse_paper({"paperId": "p", "openAccessPdf": {"url": ""}})
    assert rec.title == "(untitled)"
    assert rec.abstract is None and rec.doi is None and rec.venue is None
    assert rec.open_access_pdf_url is None and rec.citation_count is None
    assert rec.authors == [] and rec.concepts == []


@respx.mock
async def test_search_params_and_paging() -> None:
    route = respx.get(f"{BASE}/paper/search").mock(
        return_value=httpx.Response(200, json={"total": 31, "data": [PAPER]})
    )
    page = await SemanticScholarProvider().search("dense", 3, 10, SearchFilters(2019, None, True))
    assert page.total == 31 and page.provider == "semantic_scholar" and page.results[0].title == "Dense Retrieval"
    params = route.calls.last.request.url.params
    assert params["offset"] == "20" and params["limit"] == "10"
    assert params["year"] == "2019-" and "openAccessPdf" in params
    assert "x-api-key" not in route.calls.last.request.headers


@respx.mock
async def test_get_by_doi_and_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "semantic_scholar_api_key", "s2-key")
    route = respx.get(f"{BASE}/paper/DOI:10.18653/v1/x").mock(return_value=httpx.Response(200, json=PAPER))
    rec = await SemanticScholarProvider().get("10.18653/v1/x")
    assert rec.external_id == "abc123"
    assert route.calls.last.request.headers["x-api-key"] == "s2-key"


@pytest.mark.parametrize(
    ("status", "exc"),
    [(404, NotFoundError), (429, RateLimitedError), (503, ExternalServiceError)],
)
@respx.mock
async def test_http_errors_are_mapped(status: int, exc: type[Exception]) -> None:
    respx.get(f"{BASE}/paper/zzz").mock(return_value=httpx.Response(status))
    with pytest.raises(exc):
        await SemanticScholarProvider().get("zzz")


@respx.mock
async def test_transport_error_is_mapped() -> None:
    respx.get(f"{BASE}/paper/search").mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(ExternalServiceError, match="unreachable"):
        await SemanticScholarProvider().search("x", 1, 5, SearchFilters())


def test_provider_registry() -> None:
    assert get_provider("semantic_scholar").name == "semantic_scholar"
    assert get_provider("openalex").name == "openalex"
    from app.core.errors import ValidationAppError

    with pytest.raises(ValidationAppError):
        get_provider("arxiv")
