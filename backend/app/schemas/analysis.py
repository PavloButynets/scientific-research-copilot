from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import APIModel


class SessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    collection_id: UUID | None = None


class SessionOut(APIModel):
    id: UUID
    title: str
    collection_id: UUID | None
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class CitationOut(APIModel):
    id: UUID
    marker: int
    chunk_id: UUID | None  # null when the source document was re-processed after the answer
    document_id: UUID
    document_title: str | None = None
    publication_id: UUID | None = None
    excerpt: str
    page_start: int | None
    page_end: int | None
    score: float | None
    cited_in_answer: bool


class MessageOut(APIModel):
    id: UUID
    role: str
    content: str
    answer_mode: str | None
    strategy: str | None
    token_budget: int | None
    context_tokens: int | None
    latency_ms: float | None
    llm_model: str | None
    usage: dict[str, Any] | None
    diagnostics: dict[str, Any] | None
    created_at: datetime
    citations: list[CitationOut] = []


class SessionDetail(SessionOut):
    messages: list[MessageOut]


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=4000)
    strategy: str = "sa_bcrag"
    budget: int = Field(default=2000, ge=100, le=50_000)
    params: dict[str, Any] = Field(default_factory=dict)
    mode: Literal["auto", "generate", "extractive"] = "auto"


class AskResponse(BaseModel):
    session_id: UUID
    question: MessageOut
    answer: MessageOut
