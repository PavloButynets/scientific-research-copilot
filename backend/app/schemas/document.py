from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl, computed_field

from app.models.document import DocumentStatus
from app.schemas.common import APIModel


class DocumentOut(APIModel):
    id: UUID
    publication_id: UUID | None
    title: str
    source_type: str
    source_url: str | None
    original_filename: str | None
    size_bytes: int | None
    page_count: int | None
    status: DocumentStatus
    error_message: str | None
    attempts: int
    chunk_count: int
    embedding_model: str | None
    created_at: datetime
    updated_at: datetime
    processed_at: datetime | None
    storage_path: str | None = Field(default=None, exclude=True)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def has_file(self) -> bool:
        """True when the PDF is stored and can be downloaded via /documents/{id}/file."""
        return self.storage_path is not None


class DocumentImportUrl(BaseModel):
    url: HttpUrl
    publication_id: UUID | None = None
    title: str | None = None


class ChunkOut(APIModel):
    id: UUID
    document_id: UUID
    ordinal: int
    text: str
    token_count: int
    page_start: int | None
    page_end: int | None
    section: str | None
    section_title: str | None
