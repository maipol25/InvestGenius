"""Initial schema for reports, market_cache, rate_limits + pgvector extension.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-21 19:40:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "reports",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("ticker", sa.String(length=24), nullable=False),
        sa.Column("asset_type", sa.String(length=16), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("strategy_id", sa.String(length=64), nullable=False),
        sa.Column("is_preset", sa.Boolean(), nullable=False),
        sa.Column("report_json", _json_type(), nullable=False),
        sa.Column("telemetry_json", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reports_ticker", "reports", ["ticker"], unique=False)
    op.create_index("ix_reports_language", "reports", ["language"], unique=False)
    op.create_index("ix_reports_is_preset", "reports", ["is_preset"], unique=False)
    op.create_index(
        "ix_reports_preset_lang_ticker",
        "reports",
        ["is_preset", "language", "ticker"],
        unique=False,
    )

    op.create_table(
        "market_cache",
        sa.Column("cache_key", sa.String(length=255), nullable=False),
        sa.Column("payload_json", _json_type(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("cache_key"),
    )
    op.create_index("ix_market_cache_expires_at", "market_cache", ["expires_at"], unique=False)

    op.create_table(
        "rate_limits",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("client_ip", sa.String(length=64), nullable=False),
        sa.Column("date_bucket", sa.String(length=16), nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("client_ip", "date_bucket", name="uq_rate_limits_ip_date"),
    )


def downgrade() -> None:
    op.drop_table("rate_limits")
    op.drop_index("ix_market_cache_expires_at", table_name="market_cache")
    op.drop_table("market_cache")
    op.drop_index("ix_reports_preset_lang_ticker", table_name="reports")
    op.drop_index("ix_reports_is_preset", table_name="reports")
    op.drop_index("ix_reports_language", table_name="reports")
    op.drop_index("ix_reports_ticker", table_name="reports")
    op.drop_table("reports")
