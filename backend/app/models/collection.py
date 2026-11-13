import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPkMixin

if TYPE_CHECKING:
    from app.models.publication import Publication


class ResearchCollection(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "research_collections"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    items: Mapped[list["CollectionPublication"]] = relationship(
        back_populates="collection", cascade="all, delete-orphan"
    )


class CollectionPublication(Base):
    __tablename__ = "collection_publications"

    collection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_collections.id", ondelete="CASCADE"), primary_key=True
    )
    publication_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("publications.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    note: Mapped[str | None] = mapped_column(Text)

    collection: Mapped[ResearchCollection] = relationship(back_populates="items")
    publication: Mapped["Publication"] = relationship(lazy="joined")
