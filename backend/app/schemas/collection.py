from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import APIModel
from app.schemas.publication import PublicationOut


class CollectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)


class CollectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)


class CollectionOut(APIModel):
    id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    publication_count: int = 0
    ready_document_count: int = 0


class CollectionDetail(CollectionOut):
    publications: list[PublicationOut]


class CollectionItemAdd(BaseModel):
    publication_id: UUID
    note: str | None = Field(default=None, max_length=2000)
