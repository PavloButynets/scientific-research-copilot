"""Persistence of provider records into the library (idempotent upserts)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import NotFoundError
from app.models import (
    Author,
    CollectionPublication,
    Document,
    DocumentStatus,
    Publication,
    PublicationAuthor,
)
from app.publications.types import PublicationRecord
from app.schemas.publication import AuthorOut, PublicationOut


async def upsert_publication(db: AsyncSession, rec: PublicationRecord) -> Publication:
    existing = await db.scalar(
        select(Publication).where(Publication.source == rec.source, Publication.external_id == rec.external_id)
    )
    pub = existing or Publication(source=rec.source, external_id=rec.external_id, title=rec.title)
    for field in (
        "title",
        "abstract",
        "doi",
        "publication_year",
        "venue",
        "citation_count",
        "landing_page_url",
        "open_access_pdf_url",
        "is_open_access",
        "concepts",
    ):
        setattr(pub, field, getattr(rec, field))
    if existing is None:
        db.add(pub)
        await db.flush()
        for pos, a in enumerate(rec.authors):
            author = await db.scalar(
                select(Author).where(Author.source == rec.source, Author.external_id == a.external_id)
            )
            if author is None:
                author = Author(
                    source=rec.source, external_id=a.external_id, display_name=a.display_name, orcid=a.orcid
                )
                db.add(author)
                await db.flush()
            db.add(PublicationAuthor(publication_id=pub.id, author_id=author.id, position=pos))
    await db.flush()
    return pub


async def get_publication(db: AsyncSession, pub_id: uuid.UUID) -> Publication:
    pub = await db.scalar(
        select(Publication).where(Publication.id == pub_id).options(selectinload(Publication.author_links))
    )
    if pub is None:
        raise NotFoundError("Publication not found")
    return pub


async def to_out(db: AsyncSession, pubs: list[Publication]) -> list[PublicationOut]:
    """Map ORM publications to API contracts with aggregated document/collection info."""
    if not pubs:
        return []
    ids = [p.id for p in pubs]
    doc_rows = (
        await db.execute(
            select(
                Document.publication_id,
                func.count(),
                func.count().filter(Document.status == DocumentStatus.READY),
            )
            .where(Document.publication_id.in_(ids))
            .group_by(Document.publication_id)
        )
    ).all()
    docs = {r[0]: (r[1], r[2]) for r in doc_rows}
    coll_rows = (
        await db.execute(
            select(CollectionPublication.publication_id, CollectionPublication.collection_id).where(
                CollectionPublication.publication_id.in_(ids)
            )
        )
    ).all()
    colls: dict[uuid.UUID, list[uuid.UUID]] = {}
    for pid, cid in coll_rows:
        colls.setdefault(pid, []).append(cid)
    pdf_rows = (
        await db.execute(
            select(Document.publication_id, Document.id)
            .where(Document.publication_id.in_(ids), Document.storage_path.is_not(None))
            .order_by(
                Document.publication_id,
                (Document.status == DocumentStatus.READY).desc(),
                Document.created_at.desc(),
            )
        )
    ).all()
    pdf_doc: dict[uuid.UUID, uuid.UUID] = {}
    for pid, did in pdf_rows:
        pdf_doc.setdefault(pid, did)
    out = []
    for p in pubs:
        total, ready = docs.get(p.id, (0, 0))
        out.append(
            PublicationOut(
                id=p.id,
                created_at=p.created_at,
                source=p.source,
                external_id=p.external_id,
                title=p.title,
                abstract=p.abstract,
                doi=p.doi,
                publication_year=p.publication_year,
                venue=p.venue,
                citation_count=p.citation_count,
                landing_page_url=p.landing_page_url,
                open_access_pdf_url=p.open_access_pdf_url,
                is_open_access=p.is_open_access,
                concepts=p.concepts or [],
                authors=[
                    AuthorOut(
                        display_name=link.author.display_name,
                        external_id=link.author.external_id,
                        orcid=link.author.orcid,
                    )
                    for link in p.author_links
                ],
                document_count=total,
                ready_document_count=ready,
                collection_ids=colls.get(p.id, []),
                pdf_document_id=pdf_doc.get(p.id),
            )
        )
    return out
