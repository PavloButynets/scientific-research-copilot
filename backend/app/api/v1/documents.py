import uuid

from fastapi import APIRouter, File, Form, Query, UploadFile, status
from sqlalchemy import func, select

from app.api.deps import DB
from app.core.errors import NotFoundError
from app.documents import service
from app.models import Document, DocumentChunk, DocumentStatus
from app.schemas.common import Page
from app.schemas.document import ChunkOut, DocumentImportUrl, DocumentOut

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def upload(
    db: DB,
    file: UploadFile = File(..., description="PDF file"),
    publication_id: uuid.UUID | None = Form(None),
    collection_id: uuid.UUID | None = Form(None),
    title: str | None = Form(None, max_length=500),
) -> DocumentOut:
    """Upload a PDF; processing (extraction, chunking, embedding) runs asynchronously."""
    doc = await service.create_upload_document(db, file, publication_id, collection_id, title)
    return DocumentOut.model_validate(doc)


@router.post("/import-url", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def import_url(db: DB, body: DocumentImportUrl) -> DocumentOut:
    doc = await service.create_url_document(db, str(body.url), body.publication_id, body.title)
    return DocumentOut.model_validate(doc)


@router.get("", response_model=Page[DocumentOut])
async def list_documents(
    db: DB,
    status_filter: DocumentStatus | None = Query(None, alias="status"),
    publication_id: uuid.UUID | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
) -> Page[DocumentOut]:
    stmt = select(Document)
    if status_filter:
        stmt = stmt.where(Document.status == status_filter)
    if publication_id:
        stmt = stmt.where(Document.publication_id == publication_id)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await db.scalars(
        stmt.order_by(Document.created_at.desc(), Document.id).offset((page - 1) * per_page).limit(per_page)
    )
    return Page(items=[DocumentOut.model_validate(d) for d in rows], total=total, page=page, per_page=per_page)


async def _get(db: DB, document_id: uuid.UUID) -> Document:
    doc = await db.get(Document, document_id)
    if doc is None:
        raise NotFoundError("Document not found")
    return doc


@router.get("/{document_id}", response_model=DocumentOut)
async def get_status(db: DB, document_id: uuid.UUID) -> DocumentOut:
    return DocumentOut.model_validate(await _get(db, document_id))


@router.get("/{document_id}/chunks", response_model=Page[ChunkOut])
async def list_chunks(
    db: DB, document_id: uuid.UUID, page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=200)
) -> Page[ChunkOut]:
    doc = await _get(db, document_id)
    rows = await db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == doc.id)
        .order_by(DocumentChunk.ordinal)
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    return Page(items=[ChunkOut.model_validate(c) for c in rows], total=doc.chunk_count, page=page, per_page=per_page)


@router.post("/{document_id}/retry", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def retry(db: DB, document_id: uuid.UUID) -> DocumentOut:
    return DocumentOut.model_validate(await service.retry_document(db, document_id))


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(db: DB, document_id: uuid.UUID) -> None:
    await db.delete(await _get(db, document_id))
    await db.commit()
