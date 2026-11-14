from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](APIModel):
    items: list[T]
    total: int | None
    page: int
    per_page: int


class ErrorBody(BaseModel):
    code: str
    message: str
    details: object | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class Timestamped(APIModel):
    id: UUID
    created_at: datetime
