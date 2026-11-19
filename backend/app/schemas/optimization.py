from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ParamSpec(BaseModel):
    name: str
    type: str
    min: float | None = None
    max: float | None = None
    step: float | None = None
    description: str | None = None
    default: Any = None


class StrategyOut(BaseModel):
    name: str
    label: str
    description: str
    params: list[ParamSpec]


class SelectedChunk(BaseModel):
    chunk_id: UUID
    document_id: UUID
    document_title: str
    text: str
    token_count: int
    relevance: float
    section: str | None
    page_start: int | None
    page_end: int | None
    step: int
    marginal_gain: float
    gain_per_token: float
    components: dict[str, float]


class RejectedOut(BaseModel):
    chunk_id: UUID
    reason: str


class ContextMetrics(BaseModel):
    context_tokens: int
    budget: int
    budget_utilization: float
    chunk_count: int
    redundancy: float
    coverage: float
    section_distribution: dict[str, int]
    document_count: int


class OptimizeRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    collection_id: UUID | None = None
    document_ids: list[UUID] | None = None
    strategy: str = "sa_bcrag"
    budget: int = Field(default=2000, ge=0, le=100_000)
    params: dict[str, Any] = Field(default_factory=dict)
    candidates: int = Field(default=40, ge=1, le=200)


class OptimizeResponse(BaseModel):
    strategy: str
    params: dict[str, Any]
    query: str
    candidate_count: int
    selected: list[SelectedChunk]
    rejected: list[RejectedOut]
    objective_value: float | None
    runtime_ms: float
    retrieval_ms: float
    metrics: ContextMetrics
    notes: list[str]


class CompareRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    collection_id: UUID | None = None
    document_ids: list[UUID] | None = None
    strategies: list[str] = Field(default_factory=lambda: ["top_k", "budgeted_top_k", "mmr", "sa_bcrag"])
    budget: int = Field(default=2000, ge=0, le=100_000)
    params: dict[str, dict[str, Any]] = Field(default_factory=dict)
    candidates: int = Field(default=40, ge=1, le=200)


class CompareResponse(BaseModel):
    query: str
    candidate_count: int
    results: list[OptimizeResponse]
