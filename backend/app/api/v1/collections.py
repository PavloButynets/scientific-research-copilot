import uuid

from fastapi import APIRouter, status
from sqlalchemy import func, select

from app.api.deps import DB
from app.collections import service
from app.models import CollectionPublication, Publication, ResearchCollection
from app.publications import service as pubs
from app.schemas.collection import (
    CollectionCreate,
    CollectionDetail,
    CollectionItemAdd,
    CollectionOut,
    CollectionUpdate,
)

router = APIRouter(prefix="/collections", tags=["collections"])


async def _out(db: DB, c: ResearchCollection) -> CollectionOut:
    stats = await service.collection_stats(db, [c.id])
    return service.collection_out(c, stats[c.id])


@router.get("", response_model=list[CollectionOut])
async def list_collections(db: DB) -> list[CollectionOut]:
    rows = list(await db.scalars(select(ResearchCollection).order_by(ResearchCollection.updated_at.desc())))
    stats = await service.collection_stats(db, [c.id for c in rows])
    return [service.collection_out(c, stats[c.id]) for c in rows]


@router.post("", response_model=CollectionOut, status_code=status.HTTP_201_CREATED)
async def create(db: DB, body: CollectionCreate) -> CollectionOut:
    c = ResearchCollection(name=body.name.strip(), description=body.description)
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return await _out(db, c)


@router.get("/{collection_id}", response_model=CollectionDetail)
async def get_one(db: DB, collection_id: uuid.UUID) -> CollectionDetail:
    c = await service.get_collection(db, collection_id)
    rows = list(
        await db.scalars(
            select(Publication)
            .join(CollectionPublication)
            .where(CollectionPublication.collection_id == collection_id)
            .order_by(CollectionPublication.added_at.desc())
        )
    )
    base = await _out(db, c)
    return CollectionDetail(**base.model_dump(), publications=await pubs.to_out(db, rows))


@router.patch("/{collection_id}", response_model=CollectionOut)
async def update(db: DB, collection_id: uuid.UUID, body: CollectionUpdate) -> CollectionOut:
    c = await service.get_collection(db, collection_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    await db.commit()
    await db.refresh(c)
    return await _out(db, c)


@router.delete("/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(db: DB, collection_id: uuid.UUID) -> None:
    c = await service.get_collection(db, collection_id)
    await db.delete(c)
    await db.commit()


@router.post("/{collection_id}/publications", response_model=CollectionOut, status_code=status.HTTP_201_CREATED)
async def add_item(db: DB, collection_id: uuid.UUID, body: CollectionItemAdd) -> CollectionOut:
    await service.add_publication(db, collection_id, body.publication_id, body.note)
    c = await service.get_collection(db, collection_id)
    c.updated_at = func.now()  # membership changed -> collection is "recently updated"
    await db.commit()
    await db.refresh(c)
    return await _out(db, c)


@router.delete("/{collection_id}/publications/{publication_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_item(db: DB, collection_id: uuid.UUID, publication_id: uuid.UUID) -> None:
    await service.remove_publication(db, collection_id, publication_id)
    c = await service.get_collection(db, collection_id)
    c.updated_at = func.now()
    await db.commit()
