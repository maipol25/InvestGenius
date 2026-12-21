"""Add research_documents and research_chunks tables with PostgreSQL pgvector + tsvector indexes.

Revision ID: 0002_research_documents
Revises: 0001_initial_schema
Create Date: 2026-12-21 20:22:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_research_documents"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "research_documents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("ticker", sa.String(length=24), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("doc_type", sa.String(length=32), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_research_documents_ticker", "research_documents", ["ticker"], unique=False)

    op.create_table(
        "research_chunks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("ticker", sa.String(length=24), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=False),
        sa.Column("page_end", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding_json", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["research_documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_research_chunks_document_id", "research_chunks", ["document_id"], unique=False)
    op.create_index("ix_research_chunks_ticker", "research_chunks", ["ticker"], unique=False)
    op.create_index("ix_research_chunks_ticker_doc", "research_chunks", ["ticker", "document_id"], unique=False)

    # Native PostgreSQL pgvector (384d) + tsvector GIN full-text index for Hybrid Search
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE research_chunks ADD COLUMN IF NOT EXISTS embedding vector(384)")
        op.execute(
            "ALTER TABLE research_chunks ADD COLUMN IF NOT EXISTS search_tsv tsvector "
            "GENERATED ALWAYS AS (to_tsvector('simple', coalesce(content, ''))) STORED"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_research_chunks_tsv "
            "ON research_chunks USING GIN (search_tsv)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_research_chunks_embedding_hnsw "
            "ON research_chunks USING hnsw (embedding vector_cosine_ops)"
        )


def downgrade() -> None:
    op.drop_index("ix_research_chunks_ticker_doc", table_name="research_chunks")
    op.drop_index("ix_research_chunks_ticker", table_name="research_chunks")
    op.drop_index("ix_research_chunks_document_id", table_name="research_chunks")
    op.drop_table("research_chunks")
    op.drop_index("ix_research_documents_ticker", table_name="research_documents")
    op.drop_table("research_documents")
