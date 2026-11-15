from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import DB
from app.core.config import get_settings
from app.models import (
    AnalysisMessage,
    Document,
    DocumentChunk,
    DocumentStatus,
    Experiment,
    Publication,
    ResearchCollection,
)
from app.optimization.registry import strategy_names

router = APIRouter(prefix="/system", tags=["system"])


class SystemInfo(BaseModel):
    app_name: str
    environment: str
    llm_provider: str
    llm_configured: bool
    llm_model: str | None
    embedding_provider: str
    embedding_model: str
    embedding_dim: int
    reranker_enabled: bool
    strategies: list[str]
    default_strategy: str
    default_budget: int


class DashboardStats(BaseModel):
    publications: int
    collections: int
    documents: int
    documents_ready: int
    documents_processing: int
    documents_failed: int
    chunks: int
    answers: int
    experiments: int


@router.get("/info", response_model=SystemInfo)
async def info() -> SystemInfo:
    s = get_settings()
    return SystemInfo(
        app_name=s.app_name,
        environment=s.environment,
        llm_provider=s.llm_provider,
        llm_configured=s.llm_configured,
        llm_model=s.llm_model if s.llm_configured else None,
        embedding_provider=s.embedding_provider,
        embedding_model=s.embedding_model if s.embedding_provider != "hash" else f"hash-{s.embedding_dim}",
        embedding_dim=s.embedding_dim,
        reranker_enabled=s.reranker_enabled,
        strategies=strategy_names(),
        default_strategy=s.default_strategy,
        default_budget=s.default_context_budget,
    )


@router.get("/stats", response_model=DashboardStats)
async def stats(db: DB) -> DashboardStats:
    async def count(stmt) -> int:
        return int(await db.scalar(stmt) or 0)

    processing = [
        DocumentStatus.PENDING,
        DocumentStatus.DOWNLOADING,
        DocumentStatus.EXTRACTING,
        DocumentStatus.EMBEDDING,
    ]
    return DashboardStats(
        publications=await count(select(func.count()).select_from(Publication)),
        collections=await count(select(func.count()).select_from(ResearchCollection)),
        documents=await count(select(func.count()).select_from(Document)),
        documents_ready=await count(select(func.count()).where(Document.status == DocumentStatus.READY)),
        documents_processing=await count(select(func.count()).where(Document.status.in_(processing))),
        documents_failed=await count(select(func.count()).where(Document.status == DocumentStatus.FAILED)),
        chunks=await count(select(func.count()).select_from(DocumentChunk)),
        answers=await count(select(func.count()).where(AnalysisMessage.role == "assistant")),
        experiments=await count(select(func.count()).select_from(Experiment)),
    )
