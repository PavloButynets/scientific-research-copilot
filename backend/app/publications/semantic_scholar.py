"""Semantic Scholar provider (optional, via the same provider abstraction)."""

from __future__ import annotations

import httpx

from app.core.config import get_settings
from app.core.errors import ExternalServiceError, NotFoundError, RateLimitedError
from app.core.http import get_json_with_retry, make_client
from app.publications.base import PublicationProvider
from app.publications.types import AuthorRecord, PublicationRecord, SearchFilters, SearchPage

_FIELDS = (
    "paperId,title,abstract,year,venue,citationCount,externalIds,url,openAccessPdf,isOpenAccess,authors,fieldsOfStudy"
)


def parse_paper(p: dict) -> PublicationRecord:
    ext = p.get("externalIds") or {}
    pdf = (p.get("openAccessPdf") or {}).get("url") or None
    return PublicationRecord(
        source="semantic_scholar",
        external_id=p["paperId"],
        title=p.get("title") or "(untitled)",
        abstract=p.get("abstract"),
        doi=(ext.get("DOI") or "").lower() or None,
        publication_year=p.get("year"),
        venue=p.get("venue") or None,
        citation_count=p.get("citationCount"),
        landing_page_url=p.get("url"),
        open_access_pdf_url=pdf,
        is_open_access=p.get("isOpenAccess"),
        authors=[
            AuthorRecord(external_id=a.get("authorId") or a["name"], display_name=a["name"])
            for a in p.get("authors") or []
            if a.get("name")
        ],
        concepts=list(p.get("fieldsOfStudy") or []),
    )


class SemanticScholarProvider(PublicationProvider):
    name = "semantic_scholar"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    async def _get(self, path: str, params: dict) -> dict:
        s = get_settings()
        headers = {"x-api-key": s.semantic_scholar_api_key} if s.semantic_scholar_api_key else None
        client = self._client or make_client()
        try:
            return await get_json_with_retry(
                client, f"{s.semantic_scholar_base_url}{path}", params=params, headers=headers
            )
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code == 404:
                raise NotFoundError("Publication not found in Semantic Scholar") from exc
            if code == 429:
                raise RateLimitedError(
                    "Semantic Scholar rate limit reached (configure SEMANTIC_SCHOLAR_API_KEY)"
                ) from exc
            raise ExternalServiceError(f"Semantic Scholar returned HTTP {code}") from exc
        except httpx.TransportError as exc:
            raise ExternalServiceError("Semantic Scholar is unreachable") from exc
        finally:
            if self._client is None:
                await client.aclose()

    async def search(self, query: str, page: int, per_page: int, filters: SearchFilters) -> SearchPage:
        params: dict[str, str | int] = {
            "query": query,
            "offset": (page - 1) * per_page,
            "limit": per_page,
            "fields": _FIELDS,
        }
        if filters.year_from or filters.year_to:
            params["year"] = f"{filters.year_from or ''}-{filters.year_to or ''}"
        if filters.open_access_only:
            params["openAccessPdf"] = ""
        data = await self._get("/paper/search", params)
        return SearchPage(
            results=[parse_paper(p) for p in data.get("data") or []],
            total=data.get("total"),
            page=page,
            per_page=per_page,
            provider=self.name,
        )

    async def get(self, external_id: str) -> PublicationRecord:
        ident = f"DOI:{external_id}" if external_id.lower().startswith("10.") else external_id
        return parse_paper(await self._get(f"/paper/{ident}", {"fields": _FIELDS}))
