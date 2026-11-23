import httpx
import pytest
import respx

from app.core.errors import ExternalServiceError, RateLimitedError
from app.publications.openalex import OpenAlexProvider, parse_work, reconstruct_abstract
from app.publications.types import SearchFilters

WORK = {
    "id": "https://openalex.org/W123",
    "doi": "https://doi.org/10.1234/ABC",
    "display_name": "A Study",
    "publication_year": 2023,
    "cited_by_count": 7,
    "abstract_inverted_index": {"Hello": [0], "world": [1, 3], "big": [2]},
    "authorships": [{"author": {"id": "https://openalex.org/A1", "display_name": "Ada L"}}],
    "primary_location": {"landing_page_url": "https://x.org", "source": {"display_name": "J. Tests"}},
    "best_oa_location": {"pdf_url": "https://x.org/p.pdf"},
    "open_access": {"is_oa": True},
    "concepts": [{"display_name": "Testing"}],
}


def test_reconstruct_abstract() -> None:
    assert reconstruct_abstract(WORK["abstract_inverted_index"]) == "Hello world big world"
    assert reconstruct_abstract(None) is None
    assert reconstruct_abstract({}) is None


def test_parse_work() -> None:
    rec = parse_work(WORK)
    assert rec.external_id == "W123"
    assert rec.doi == "10.1234/abc"
    assert rec.authors[0].display_name == "Ada L"
    assert rec.open_access_pdf_url == "https://x.org/p.pdf"
    assert rec.venue == "J. Tests"


def test_parse_work_missing_fields_not_invented() -> None:
    rec = parse_work({"id": "https://openalex.org/W9", "display_name": "T"})
    assert rec.abstract is None and rec.doi is None and rec.citation_count is None
    assert rec.authors == []


@respx.mock
async def test_search_builds_filters() -> None:
    route = respx.get("https://api.openalex.org/works").mock(
        return_value=httpx.Response(200, json={"meta": {"count": 1}, "results": [WORK]})
    )
    page = await OpenAlexProvider().search("rag", 2, 5, SearchFilters(2020, 2024, True, "cited_by_count"))
    assert page.total == 1 and page.results[0].title == "A Study"
    params = route.calls.last.request.url.params
    assert params["page"] == "2" and params["per-page"] == "5"
    assert "is_oa:true" in params["filter"] and "from_publication_date:2020-01-01" in params["filter"]
    assert params["sort"] == "cited_by_count:desc"


@respx.mock
async def test_rate_limit_maps_to_429_with_retry_after() -> None:
    respx.get("https://api.openalex.org/works").mock(return_value=httpx.Response(429, headers={"retry-after": "36"}))
    with pytest.raises(RateLimitedError) as err:
        await OpenAlexProvider().search("rag", 1, 5, SearchFilters())
    assert "36s" in err.value.message and err.value.details["retry_after_s"] == 36


@respx.mock
async def test_api_key_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "openalex_api_key", "k-123")
    route = respx.get("https://api.openalex.org/works").mock(
        return_value=httpx.Response(200, json={"meta": {"count": 0}, "results": []})
    )
    await OpenAlexProvider().search("rag", 1, 5, SearchFilters())
    assert route.calls.last.request.url.params["api_key"] == "k-123"


@respx.mock
async def test_server_error_maps_to_502() -> None:
    respx.get("https://api.openalex.org/works").mock(return_value=httpx.Response(503))
    with pytest.raises(ExternalServiceError):
        await OpenAlexProvider().search("rag", 1, 5, SearchFilters())
