"""OpenAlex provider (https://docs.openalex.org). Primary publication search source.

Abstracts are reconstructed from OpenAlex's inverted index; when no abstract is
present we return ``None`` rather than synthesising one.
"""

from __future__ import annotations

import httpx

from app.core.config import get_settings
from app.core.errors import ExternalServiceError, NotFoundError, RateLimitedError
from app.core.http import get_json_with_retry, make_client
from app.core.logging import get_logger
from app.publications.base import PublicationProvider
from app.publications.types import AuthorRecord, PublicationRecord, SearchFilters, SearchPage

log = get_logger(__name__)

_SELECT = (
    "id,doi,title,display_name,publication_year,cited_by_count,abstract_inverted_index,"
    "authorships,primary_location,best_oa_location,open_access,concepts"
)
_SORTS = {
    "relevance": "relevance_score:desc",
    "cited_by_count": "cited_by_count:desc",
    "publication_year": "publication_year:desc",
}


def reconstruct_abstract(inverted: dict[str, list[int]] | None) -> str | None:
    if not inverted:
        return None
    positions: list[tuple[int, str]] = [(p, w) for w, ps in inverted.items() for p in ps]
    if not positions:
        return None
    positions.sort()
    return " ".join(w for _, w in positions)


def _short_id(url: str | None) -> str:
    return (url or "").rstrip("/").rsplit("/", 1)[-1]


def _clean_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    return doi.removeprefix("https://doi.org/").removeprefix("http://doi.org/").lower()


def parse_work(w: dict) -> PublicationRecord:
    primary = w.get("primary_location") or {}
    best_oa = w.get("best_oa_location") or {}
    source = primary.get("source") or {}
    oa = w.get("open_access") or {}
    authors = []
    for a in w.get("authorships") or []:
        au = a.get("author") or {}
        if au.get("display_name"):
            authors.append(
                AuthorRecord(
                    external_id=_short_id(au.get("id")) or au["display_name"],
                    display_name=au["display_name"],
                    orcid=au.get("orcid"),
                )
            )
    pdf = best_oa.get("pdf_url") or primary.get("pdf_url")
    return PublicationRecord(
        source="openalex",
        external_id=_short_id(w.get("id")),
        title=w.get("display_name") or w.get("title") or "(untitled)",
        abstract=reconstruct_abstract(w.get("abstract_inverted_index")),
        doi=_clean_doi(w.get("doi")),
        publication_year=w.get("publication_year"),
        venue=source.get("display_name"),
        citation_count=w.get("cited_by_count"),
        landing_page_url=primary.get("landing_page_url") or w.get("doi"),
        open_access_pdf_url=pdf,
        is_open_access=oa.get("is_oa"),
        authors=authors,
        concepts=[c["display_name"] for c in (w.get("concepts") or [])[:8] if c.get("display_name")],
    )


class OpenAlexProvider(PublicationProvider):
    name = "openalex"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def _params(self) -> dict[str, str]:
        s = get_settings()
        params: dict[str, str] = {}
        if s.openalex_mailto:
            params["mailto"] = s.openalex_mailto
        if s.openalex_api_key:
            params["api_key"] = s.openalex_api_key
        return params

    async def _get(self, path: str, params: dict) -> dict:
        url = f"{get_settings().openalex_base_url}{path}"
        client = self._client or make_client()
        try:
            return await get_json_with_retry(client, url, params={**self._params(), **params})
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code == 404:
                raise NotFoundError("Publication not found in OpenAlex") from exc
            if code == 429:
                wait = exc.response.headers.get("retry-after")
                hint = "" if get_settings().openalex_api_key else " Set OPENALEX_API_KEY (free key) to avoid this."
                base = f"OpenAlex rate limit reached - retry in {wait}s." if wait else "OpenAlex rate limit reached."
                raise RateLimitedError(
                    base + hint,
                    details={
                        "retry_after_s": int(wait) if wait and wait.isdigit() else None,
                        "hint": hint.strip() or None,
                    },
                ) from exc
            log.warning("openalex_http_error", status=code, url=url)
            raise ExternalServiceError(f"OpenAlex returned HTTP {code}") from exc
        except httpx.TransportError as exc:
            raise ExternalServiceError("OpenAlex is unreachable") from exc
        finally:
            if self._client is None:
                await client.aclose()

    async def search(self, query: str, page: int, per_page: int, filters: SearchFilters) -> SearchPage:
        flt = []
        if filters.year_from:
            flt.append(f"from_publication_date:{filters.year_from}-01-01")
        if filters.year_to:
            flt.append(f"to_publication_date:{filters.year_to}-12-31")
        if filters.open_access_only:
            flt.append("is_oa:true")
        params: dict[str, str | int] = {
            "search": query,
            "page": page,
            "per-page": per_page,
            "select": _SELECT,
            "sort": _SORTS.get(filters.sort, _SORTS["relevance"]),
        }
        if flt:
            params["filter"] = ",".join(flt)
        data = await self._get("/works", params)
        return SearchPage(
            results=[parse_work(w) for w in data.get("results", [])],
            total=(data.get("meta") or {}).get("count"),
            page=page,
            per_page=per_page,
            provider=self.name,
        )

    async def get(self, external_id: str) -> PublicationRecord:
        ident = external_id
        if ident.lower().startswith("10."):
            ident = f"doi:{ident}"
        data = await self._get(f"/works/{ident}", {"select": _SELECT})
        return parse_work(data)
