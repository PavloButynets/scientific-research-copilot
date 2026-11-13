import uuid

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPkMixin


class AnalysisSession(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "analysis_sessions"

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    collection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_collections.id", ondelete="SET NULL"), index=True
    )

    messages: Mapped[list["AnalysisMessage"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="AnalysisMessage.created_at",
    )


class AnalysisMessage(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "analysis_messages"

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("analysis_sessions.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # generated | extractive | insufficient_evidence
    answer_mode: Mapped[str | None] = mapped_column(String(32))
    strategy: Mapped[str | None] = mapped_column(String(64))
    token_budget: Mapped[int | None] = mapped_column(Integer)
    context_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    llm_model: Mapped[str | None] = mapped_column(String(128))
    usage: Mapped[dict | None] = mapped_column(JSONB)
    diagnostics: Mapped[dict | None] = mapped_column(JSONB)

    session: Mapped[AnalysisSession] = relationship(back_populates="messages")
    citations: Mapped[list["Citation"]] = relationship(
        back_populates="message", cascade="all, delete-orphan", order_by="Citation.marker", lazy="selectin"
    )


class Citation(UUIDPkMixin, Base):
    __tablename__ = "citations"

    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("analysis_messages.id", ondelete="CASCADE"), index=True
    )
    # SET NULL: re-processing a document replaces its chunks, but historical answers must keep
    # their evidence (excerpt + pages are stored on the citation itself).
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_chunks.id", ondelete="SET NULL"), index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    marker: Mapped[int] = mapped_column(Integer, nullable=False)  # the [n] in the answer
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[float | None] = mapped_column(Float)
    cited_in_answer: Mapped[bool] = mapped_column(default=True, nullable=False)

    message: Mapped[AnalysisMessage] = relationship(back_populates="citations")
