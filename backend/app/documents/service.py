"""Document creation (upload / URL import), validation and job enqueueing."""

from __future__ import annotations

import uuid

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.collections.service import add_publication, get_collection
from app.core.config import get_settings
from app.core.errors import NotFoundError, ValidationAppError
from app.documents.storage import is_pdf, save_pdf
from app.models import Document, DocumentStatus, Publication
from app.workers.tasks import enqueue_document

_ALLOWED_CT = {"application/pdf", "application/x-pdf", "application/octet-stream", ""}


async def _read_limited(file: UploadFile, limit: int) -> bytes:
    buf = bytearray()
    while chunk := await file.read(1024 * 1024):
        buf.extend(chunk)
        if len(buf) > limit:
            raise ValidationAppError(f"File exceeds the {limit // (1024 * 1024)} MB upload limit")
    return bytes(buf)


async def create_upload_document(
    db: AsyncSession,
    file: UploadFile,
    publication_id: uuid.UUID | None,
    collection_id: uuid.UUID | None,
    title: str | None,
) -> Document:
    s = get_settings()
    filename = (file.filename or "document.pdf").replace("/", "_").replace("\\", "_")[:255]
    if not filename.lower().endswith(".pdf"):
        raise ValidationAppError("Only .pdf files are accepted")
    if (file.content_type or "") not in _ALLOWED_CT:
        raise ValidationAppError(f"Unsupported content type {file.content_type}")
    data = await _read_limited(file, s.max_upload_bytes)
    if not data:
        raise ValidationAppError("Uploaded file is empty")
    if not is_pdf(data):
        raise ValidationAppError("File content is not a valid PDF")
    if collection_id:
        await get_collection(db, collection_id)

    path, digest = save_pdf(data)
    if publication_id is not None:
        if await db.get(Publication, publication_id) is None:
            raise NotFoundError("Publication not found")
    else:
        # Uploaded PDFs without a catalogue entry get a local "upload" publication so they
        # can be organised in collections like any other paper.
        pub = await db.scalar(
            select(Publication).where(Publication.source == "upload", Publication.external_id == digest)
        )
        if pub is None:
            pub = Publication(source="upload", external_id=digest, title=title or filename, concepts=[])
            db.add(pub)
            await db.flush()
        publication_id = pub.id

    existing = await db.scalar(
        select(Document).where(Document.sha256 == digest, Document.publication_id == publication_id)
    )
    if existing is not None:
        if collection_id:
            await add_publication(db, collection_id, publication_id)
            await db.commit()
        return existing

    doc = Document(
        publication_id=publication_id,
        title=title or filename,
        source_type="upload",
        original_filename=filename,
        storage_path=path,
        sha256=digest,
        size_bytes=len(data),
        status=DocumentStatus.PENDING,
    )
    db.add(doc)
    if collection_id:
        await add_publication(db, collection_id, publication_id)
    await db.commit()
    await db.refresh(doc)
    enqueue_document(doc.id)
    return doc


async def create_url_document(
    db: AsyncSession, url: str, publication_id: uuid.UUID | None, title: str | None
) -> Document:
    if not url.lower().startswith(("http://", "https://")):
        raise ValidationAppError("Only http(s) URLs can be imported")
    if publication_id is not None:
        existing = await db.scalar(
            select(Document).where(
                Document.publication_id == publication_id,
                Document.source_url == url,
                Document.status != DocumentStatus.FAILED,
            )
        )
        if existing is not None:
            return existing
    doc = Document(
        publication_id=publication_id,
        title=(title or url)[:1000],
        source_type="url",
        source_url=url,
        status=DocumentStatus.PENDING,
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)
    enqueue_document(doc.id)
    return doc


async def retry_document(db: AsyncSession, document_id: uuid.UUID) -> Document:
    doc = await db.get(Document, document_id)
    if doc is None:
        raise NotFoundError("Document not found")
    if doc.status not in (DocumentStatus.FAILED, DocumentStatus.READY):
        raise ValidationAppError(f"Document is currently '{doc.status.value}', cannot retry")
    doc.status = DocumentStatus.PENDING
    doc.error_message = None
    await db.commit()
    await db.refresh(doc)
    enqueue_document(doc.id)
    return doc
