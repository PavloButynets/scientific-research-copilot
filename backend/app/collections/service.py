from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models import (
    CollectionPublication,
    Document,
    DocumentStatus,
    Publication,
    ResearchCollection,
)
from app.schemas.collection import CollectionOut


async def get_collection(db: AsyncSession, cid: uuid.UUID) -> ResearchCollection:
    coll = await db.get(ResearchCollection, cid)
    if coll is None:
        raise NotFoundError("Collection not found")
    return coll


async def collection_stats(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    if not ids:
        return {}
    pubs = dict(
        (
            await db.execute(
                select(CollectionPublication.collection_id, func.count())
                .where(CollectionPublication.collection_id.in_(ids))
                .group_by(CollectionPublication.collection_id)
            )
        ).all()
    )
    ready = dict(
        (
            await db.execute(
                select(CollectionPublication.collection_id, func.count(Document.id))
                .join(Document, Document.publication_id == CollectionPublication.publication_id)
                .where(
                    CollectionPublication.collection_id.in_(ids),
                    Document.status == DocumentStatus.READY,
                )
                .group_by(CollectionPublication.collection_id)
            )
        ).all()
    )
    return {i: (pubs.get(i, 0), ready.get(i, 0)) for i in ids}


def collection_out(c: ResearchCollection, stats: tuple[int, int]) -> CollectionOut:
    return CollectionOut(
        id=c.id,
        name=c.name,
        description=c.description,
        created_at=c.created_at,
        updated_at=c.updated_at,
        publication_count=stats[0],
        ready_document_count=stats[1],
    )


async def add_publication(db: AsyncSession, cid: uuid.UUID, pid: uuid.UUID, note: str | None = None) -> None:
    await get_collection(db, cid)
    if await db.get(Publication, pid) is None:
        raise NotFoundError("Publication not found")
    exists = await db.get(CollectionPublication, (cid, pid))
    if exists is None:
        db.add(CollectionPublication(collection_id=cid, publication_id=pid, note=note))
        await db.flush()


async def remove_publication(db: AsyncSession, cid: uuid.UUID, pid: uuid.UUID) -> None:
    res = await db.execute(
        delete(CollectionPublication).where(
            CollectionPublication.collection_id == cid, CollectionPublication.publication_id == pid
        )
    )
    if res.rowcount == 0:  # type: ignore[attr-defined]
        raise NotFoundError("Publication is not in this collection")


async def collection_document_ids(db: AsyncSession, cid: uuid.UUID) -> list[uuid.UUID]:
    rows = await db.scalars(
        select(Document.id)
        .join(CollectionPublication, CollectionPublication.publication_id == Document.publication_id)
        .where(CollectionPublication.collection_id == cid, Document.status == DocumentStatus.READY)
    )
    return list(rows)
