"""keep citations when a document is re-processed (chunk_id ON DELETE SET NULL)

Revision ID: 0002_citation_chunk_set_null
Revises: 0001_initial
Create Date: 2026-11-21 16:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_citation_chunk_set_null"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FK = "fk_citations_chunk_id_document_chunks"


def upgrade() -> None:
    op.alter_column("citations", "chunk_id", existing_type=sa.UUID(), nullable=True)
    op.drop_constraint(FK, "citations", type_="foreignkey")
    op.create_foreign_key(FK, "citations", "document_chunks", ["chunk_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.execute("DELETE FROM citations WHERE chunk_id IS NULL")
    op.drop_constraint(FK, "citations", type_="foreignkey")
    op.create_foreign_key(FK, "citations", "document_chunks", ["chunk_id"], ["id"], ondelete="CASCADE")
    op.alter_column("citations", "chunk_id", existing_type=sa.UUID(), nullable=False)
