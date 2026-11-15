import uuid
from typing import Literal

from fastapi import APIRouter, Query, status
from sqlalchemy import func, or_, select

from app.api.deps import DB
from app.collections import service as collections
from app.core.errors import ValidationAppError
from app.documents.service import create_url_document
from app.models import Publication
from app.publications import service
from app.publications.base import get_provider
from app.publications.types import PublicationRecord, SearchFilters
from app.schemas.common import Page
from app.schemas.document import DocumentOut
from app.schemas.publication import (
    AuthorOut,
    PublicationOut,
    SavePublicationRequest,
    SearchResponse,
    SearchResultItem,
)

router = APIRouter(prefix="/publications", tags=["publications"])
Provider = Literal["openalex", "semantic_scholar"]


def _record_out(rec: PublicationRecord, saved_id: uuid.UUID | None) -> SearchResultItem:
    return SearchResultItem(
        source=rec.source,
        external_id=rec.external_id,
        title=rec.title,
        abstract=rec.abstract,
        doi=rec.doi,
        publication_year=rec.publication_year,
        venue=rec.venue,
        citation_count=rec.citation_count,
        landing_page_url=rec.landing_page_url,
        open_access_pdf_url=rec.open_access_pdf_url,
        is_open_access=rec.is_open_access,
        concepts=rec.concepts,
        authors=[AuthorOut(display_name=a.display_name, external_id=a.external_id, orcid=a.orcid) for a in rec.authors],
        saved_id=saved_id,
    )


async def _saved_ids(db: DB, source: str, ext_ids: list[str]) -> dict[str, uuid.UUID]:
    if not ext_ids:
        return {}
    rows = await db.execute(
        select(Publication.external_id, Publication.id).where(
            Publication.source == source, Publication.external_id.in_(ext_ids)
        )
    )
    return dict(rows.all())  # type: ignore[arg-type]


@router.get("/search", response_model=SearchResponse)
async def search(
    db: DB,
    q: str = Query(min_length=2, max_length=500, description="Title, keywords or research topic"),
    page: int = Query(1, ge=1, le=500),
    per_page: int = Query(10, ge=1, le=50),
    provider: Provider = "openalex",
    year_from: int | None = Query(None, ge=1500, le=2100),
    year_to: int | None = Query(None, ge=1500, le=2100),
    open_access: bool = False,
    sort: Literal["relevance", "cited_by_count", "publication_year"] = "relevance",
) -> SearchResponse:
    if year_from and year_to and year_from > year_to:
        raise ValidationAppError("year_from must be <= year_to")
    result = await get_provider(provider).search(
        q, page, per_page, SearchFilters(year_from, year_to, open_access, sort)
    )
    saved = await _saved_ids(db, result.provider, [r.external_id for r in result.results])
    return SearchResponse(
        items=[_record_out(r, saved.get(r.external_id)) for r in result.results],
        total=result.total,
        page=page,
        per_page=per_page,
        provider=result.provider,
    )


@router.get("/external/{provider}/{external_id:path}", response_model=SearchResultItem)
async def external_details(db: DB, provider: Provider, external_id: str) -> SearchResultItem:
    rec = await get_provider(provider).get(external_id)
    saved = await _saved_ids(db, rec.source, [rec.external_id])
    return _record_out(rec, saved.get(rec.external_id))


@router.post("", response_model=PublicationOut, status_code=status.HTTP_201_CREATED)
async def save(db: DB, body: SavePublicationRequest) -> PublicationOut:
    """Save a provider publication into the library (idempotent)."""
    rec = await get_provider(body.provider).get(body.external_id)
    pub = await service.upsert_publication(db, rec)
    if body.collection_id:
        await collections.add_publication(db, body.collection_id, pub.id)
    if body.ingest_pdf and not pub.open_access_pdf_url:
        raise ValidationAppError("This publication has no open-access PDF link")
    await db.commit()
    if body.ingest_pdf:
        assert pub.open_access_pdf_url
        await create_url_document(db, pub.open_access_pdf_url, pub.id, pub.title)
    pub = await service.get_publication(db, pub.id)
    return (await service.to_out(db, [pub]))[0]


@router.get("", response_model=Page[PublicationOut])
async def list_library(
    db: DB,
    q: str | None = Query(None, max_length=200),
    collection_id: uuid.UUID | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
) -> Page[PublicationOut]:
    stmt = select(Publication)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Publication.title.ilike(like), Publication.abstract.ilike(like)))
    if collection_id:
        from app.models import CollectionPublication

        stmt = stmt.join(CollectionPublication).where(CollectionPublication.collection_id == collection_id)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await db.scalars(
        stmt.order_by(Publication.created_at.desc(), Publication.id).offset((page - 1) * per_page).limit(per_page)
    )
    return Page(items=await service.to_out(db, list(rows)), total=total, page=page, per_page=per_page)


@router.get("/{publication_id}", response_model=PublicationOut)
async def get_one(db: DB, publication_id: uuid.UUID) -> PublicationOut:
    pub = await service.get_publication(db, publication_id)
    return (await service.to_out(db, [pub]))[0]


@router.delete("/{publication_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(db: DB, publication_id: uuid.UUID) -> None:
    pub = await service.get_publication(db, publication_id)
    await db.delete(pub)
    await db.commit()


@router.post("/{publication_id}/ingest", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def ingest_open_access(db: DB, publication_id: uuid.UUID) -> DocumentOut:
    """Download and process the publication's open-access PDF in the background."""
    pub = await service.get_publication(db, publication_id)
    if not pub.open_access_pdf_url:
        raise ValidationAppError("This publication has no open-access PDF link; upload the PDF instead")
    doc = await create_url_document(db, pub.open_access_pdf_url, pub.id, pub.title)
    return DocumentOut.model_validate(doc)
