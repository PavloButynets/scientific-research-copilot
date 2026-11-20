from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.experiment import RunStatus
from app.schemas.common import APIModel


class DatasetItem(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    reference_answer: str | None = None
    relevant_chunk_ids: list[UUID] | None = None


class ExperimentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    collection_id: UUID | None = None
    strategies: list[str] = Field(min_length=1)
    budgets: list[int] = Field(min_length=1)
    strategy_params: dict[str, dict[str, Any]] = Field(default_factory=dict)
    dataset: list[DatasetItem] = Field(min_length=1, max_length=500)
    generate_answers: bool = False
    seed: int = 42


class ExperimentOut(APIModel):
    id: UUID
    name: str
    description: str | None
    collection_id: UUID | None
    strategies: list[str]
    budgets: list[int]
    strategy_params: dict[str, Any]
    dataset: list[dict[str, Any]]
    generate_answers: bool
    seed: int
    created_at: datetime
    run_count: int = 0
    last_run_status: RunStatus | None = None


class RunOut(APIModel):
    id: UUID
    experiment_id: UUID
    status: RunStatus
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    summary: dict[str, Any] | None
    created_at: datetime


class ResultOut(APIModel):
    id: UUID
    query_index: int
    query: str
    strategy: str
    budget: int
    selected_chunk_ids: list[str]
    context_tokens: int
    latency_ms: float
    metrics: dict[str, Any]
    answer: str | None


class RunDetail(RunOut):
    results: list[ResultOut]
