import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPkMixin


class RunStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class Experiment(UUIDPkMixin, TimestampMixin, Base):
    """An experiment definition: a dataset of queries + a collection + strategy/budget grid."""

    __tablename__ = "experiments"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    collection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_collections.id", ondelete="SET NULL")
    )
    strategies: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    budgets: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    strategy_params: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    # [{"query": str, "reference_answer": str | None, "relevant_chunk_ids": [..] | None}]
    dataset: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)
    generate_answers: Mapped[bool] = mapped_column(default=False, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, default=42, nullable=False)

    runs: Mapped[list["ExperimentRun"]] = relationship(
        back_populates="experiment", cascade="all, delete-orphan", order_by="ExperimentRun.created_at"
    )


class ExperimentRun(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "experiment_runs"

    experiment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("experiments.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[RunStatus] = mapped_column(
        Enum(RunStatus, name="run_status", values_callable=lambda e: [m.value for m in e]),
        default=RunStatus.QUEUED,
        nullable=False,
    )
    config_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary: Mapped[dict | None] = mapped_column(JSONB)

    experiment: Mapped[Experiment] = relationship(back_populates="runs")
    results: Mapped[list["ExperimentResult"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class ExperimentResult(UUIDPkMixin, Base):
    """One (query, strategy, budget) cell of a run, with its metrics."""

    __tablename__ = "experiment_results"

    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("experiment_runs.id", ondelete="CASCADE"), index=True
    )
    query_index: Mapped[int] = mapped_column(Integer, nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    strategy: Mapped[str] = mapped_column(String(64), nullable=False)
    budget: Mapped[int] = mapped_column(Integer, nullable=False)
    selected_chunk_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    context_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    # metric_name -> {"value": float | None, "available": bool, "reason": str | None}
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False)
    answer: Mapped[str | None] = mapped_column(Text)

    run: Mapped[ExperimentRun] = relationship(back_populates="results")
