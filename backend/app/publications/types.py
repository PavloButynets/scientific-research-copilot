"""Provider-neutral publication records returned by search providers."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class AuthorRecord:
    external_id: str
    display_name: str
    orcid: str | None = None


@dataclass
class PublicationRecord:
    source: str
    external_id: str
    title: str
    abstract: str | None
    doi: str | None
    publication_year: int | None
    venue: str | None
    citation_count: int | None
    landing_page_url: str | None
    open_access_pdf_url: str | None
    is_open_access: bool | None
    authors: list[AuthorRecord] = field(default_factory=list)
    concepts: list[str] = field(default_factory=list)


@dataclass
class SearchPage:
    results: list[PublicationRecord]
    total: int | None
    page: int
    per_page: int
    provider: str


@dataclass
class SearchFilters:
    year_from: int | None = None
    year_to: int | None = None
    open_access_only: bool = False
    sort: str = "relevance"  # relevance | cited_by_count | publication_year
