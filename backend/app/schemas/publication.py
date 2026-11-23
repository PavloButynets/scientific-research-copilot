from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import APIModel


class AuthorOut(APIModel):
    display_name: str
    external_id: str | None = None
    orcid: str | None = None


class PublicationBase(APIModel):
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
    authors: list[AuthorOut]
    concepts: list[str] = []


class SearchResultItem(PublicationBase):
    """A provider search hit. ``saved_id`` is set when it already exists in the library."""

    saved_id: UUID | None = None


class SearchResponse(BaseModel):
    items: list[SearchResultItem]
    total: int | None
    page: int
    per_page: int
    provider: str


class PublicationOut(PublicationBase):
    id: UUID
    created_at: datetime
    document_count: int = 0
    ready_document_count: int = 0
    collection_ids: list[UUID] = []
    # most recent document of this publication with a stored PDF (ready ones preferred)
    pdf_document_id: UUID | None = None


class SavePublicationRequest(BaseModel):
    provider: Literal["openalex", "semantic_scholar"] = "openalex"
    external_id: str = Field(min_length=1, max_length=255)
    collection_id: UUID | None = None
    ingest_pdf: bool = False
