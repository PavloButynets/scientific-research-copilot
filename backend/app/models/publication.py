import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPkMixin

if TYPE_CHECKING:
    from app.models.document import Document


class Publication(UUIDPkMixin, TimestampMixin, Base):
    """A scientific publication saved from a provider (or created from an upload)."""

    __tablename__ = "publications"
    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_publications_source_external_id"),
        Index("ix_publications_doi", "doi"),
        Index("ix_publications_year", "publication_year"),
    )

    source: Mapped[str] = mapped_column(String(32), nullable=False)  # openalex | semantic_scholar | upload
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    abstract: Mapped[str | None] = mapped_column(Text)
    doi: Mapped[str | None] = mapped_column(String(255))
    publication_year: Mapped[int | None] = mapped_column(Integer)
    venue: Mapped[str | None] = mapped_column(Text)
    citation_count: Mapped[int | None] = mapped_column(Integer)
    landing_page_url: Mapped[str | None] = mapped_column(Text)
    open_access_pdf_url: Mapped[str | None] = mapped_column(Text)
    is_open_access: Mapped[bool | None]
    concepts: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    raw: Mapped[dict | None] = mapped_column(JSONB)

    author_links: Mapped[list["PublicationAuthor"]] = relationship(
        back_populates="publication",
        cascade="all, delete-orphan",
        order_by="PublicationAuthor.position",
        lazy="selectin",
    )
    documents: Mapped[list["Document"]] = relationship(back_populates="publication")


class Author(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "authors"
    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_authors_source_external_id"),)

    source: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    orcid: Mapped[str | None] = mapped_column(String(64))


class PublicationAuthor(Base):
    __tablename__ = "publication_authors"

    publication_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("publications.id", ondelete="CASCADE"), primary_key=True
    )
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("authors.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    publication: Mapped[Publication] = relationship(back_populates="author_links")
    author: Mapped[Author] = relationship(lazy="joined")
