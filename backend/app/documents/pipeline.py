"""Document ingestion pipeline: download -> extract -> chunk -> embed -> persist.

Runs inside the background worker. Every stage updates ``Document.status`` and
failures are persisted with an error message so they can be diagnosed and retried.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import httpx
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.http import make_client
from app.core.logging import get_logger
from app.documents.chunking import chunk_segments
from app.documents.extraction import PDFExtractionError, extract_pdf
from app.documents.storage import is_pdf, read_file, save_pdf
from app.embeddings.provider import get_embedding_provider
from app.models import Document, DocumentChunk, DocumentStatus

log = get_logger(__name__)


class IngestionError(Exception):
    pass


async def _download(url: str) -> bytes:
    s = get_settings()
    async with make_client(timeout=s.pdf_download_timeout_s) as client:
        try:
            async with client.stream("GET", url, headers={"Accept": "application/pdf,*/*"}) as resp:
                resp.raise_for_status()
                buf = bytearray()
                async for part in resp.aiter_bytes():
                    buf.extend(part)
                    if len(buf) > s.max_upload_bytes:
                        raise IngestionError(f"Remote file exceeds {s.max_upload_mb} MB limit")
        except httpx.HTTPStatusError as exc:
            raise IngestionError(f"Download failed: HTTP {exc.response.status_code}") from exc
        except httpx.TransportError as exc:
            raise IngestionError(f"Download failed: {exc.__class__.__name__}") from exc
    data = bytes(buf)
    if not is_pdf(data):
        raise IngestionError("The URL did not return a PDF (publisher landing pages or paywalls are not supported)")
    return data


async def _set_status(db: AsyncSession, doc: Document, status: DocumentStatus) -> None:
    doc.status = status
    await db.commit()


async def process_document(db: AsyncSession, document_id: uuid.UUID) -> Document:
    doc = await db.get(Document, document_id)
    if doc is None:
        raise IngestionError(f"Document {document_id} not found")
    s = get_settings()
    doc.attempts += 1
    doc.error_message = None
    await db.commit()
    try:
        if doc.storage_path is None:
            if not doc.source_url:
                raise IngestionError("Document has neither a stored file nor a source URL")
            await _set_status(db, doc, DocumentStatus.DOWNLOADING)
            data = await _download(doc.source_url)
            doc.storage_path, doc.sha256 = save_pdf(data)
            doc.size_bytes = len(data)
        else:
            data = read_file(doc.storage_path)

        await _set_status(db, doc, DocumentStatus.EXTRACTING)
        extracted = extract_pdf(data)
        chunks = chunk_segments(extracted.segments, s.chunk_size_tokens, s.chunk_overlap_tokens)
        if not chunks:
            raise IngestionError("No text chunks could be produced from this PDF")
        doc.page_count = extracted.page_count
        if doc.source_type == "upload" and extracted.title and doc.title == doc.original_filename:
            doc.title = extracted.title[:500]

        await _set_status(db, doc, DocumentStatus.EMBEDDING)
        provider = get_embedding_provider()
        vectors = provider.embed([c.text for c in chunks])

        await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
        db.add_all(
            DocumentChunk(
                document_id=doc.id,
                ordinal=c.ordinal,
                text=c.text,
                token_count=c.token_count,
                page_start=c.page_start,
                page_end=c.page_end,
                section=c.section,
                section_title=c.section_title,
                embedding=vectors[i].tolist(),
            )
            for i, c in enumerate(chunks)
        )
        doc.chunk_count = len(chunks)
        doc.embedding_model = provider.model_name
        doc.processing_config = {
            "chunk_size_tokens": s.chunk_size_tokens,
            "chunk_overlap_tokens": s.chunk_overlap_tokens,
            "embedding_provider": provider.name,
            "embedding_model": provider.model_name,
            "sections_detected": sorted({c.section for c in chunks}),
        }
        doc.processed_at = datetime.now(UTC)
        doc.status = DocumentStatus.READY
        await db.commit()
        log.info("document_ready", document_id=str(doc.id), chunks=len(chunks))
        return doc
    except (IngestionError, PDFExtractionError) as exc:
        await db.rollback()
        return await _fail(db, document_id, str(exc))
    except Exception as exc:
        await db.rollback()
        log.exception("document_processing_crashed", document_id=str(document_id))
        first_line = (str(exc).strip().splitlines() or [""])[0][:300]
        return await _fail(db, document_id, f"Unexpected error: {exc.__class__.__name__}: {first_line}")


async def _fail(db: AsyncSession, document_id: uuid.UUID, message: str) -> Document:
    doc = await db.get(Document, document_id)
    assert doc is not None
    doc.status = DocumentStatus.FAILED
    doc.error_message = message[:2000]
    await db.commit()
    log.warning("document_failed", document_id=str(document_id), error=message)
    return doc
