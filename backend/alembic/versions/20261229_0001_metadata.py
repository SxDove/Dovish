"""Create metadata tables: instrument, trade_calendar, ingestion_run.

Revision ID: 20261229_0001
Revises:
Create Date: 2026-12-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261229_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "instrument",
        sa.Column("ts_code", sa.String(length=24), nullable=False),
        sa.Column("symbol", sa.String(length=24), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("asset_type", sa.String(length=16), nullable=False),
        sa.Column("exchange", sa.String(length=16), nullable=False),
        sa.Column("market", sa.String(length=64), nullable=True),
        sa.Column("industry", sa.String(length=96), nullable=True),
        sa.Column("list_status", sa.String(length=8), nullable=True),
        sa.Column("list_date", sa.Date(), nullable=True),
        sa.Column("delist_date", sa.Date(), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_extra", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("ts_code"),
    )
    op.create_index("ix_instrument_asset_type", "instrument", ["asset_type"])
    op.create_index("ix_instrument_exchange", "instrument", ["exchange"])
    op.create_index("ix_instrument_name", "instrument", ["name"])

    op.create_table(
        "trade_calendar",
        sa.Column("exchange", sa.String(length=16), nullable=False),
        sa.Column("cal_date", sa.Date(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("pretrade_date", sa.Date(), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("exchange", "cal_date"),
    )
    op.create_index("ix_trade_calendar_date_open", "trade_calendar", ["cal_date", "is_open"])

    op.create_table(
        "ingestion_run",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("dataset", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rows_fetched", sa.Integer(), nullable=False),
        sa.Column("rows_written", sa.Integer(), nullable=False),
        sa.Column("request_params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ingestion_run_dataset_started", "ingestion_run", ["dataset", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_ingestion_run_dataset_started", table_name="ingestion_run")
    op.drop_table("ingestion_run")
    op.drop_index("ix_trade_calendar_date_open", table_name="trade_calendar")
    op.drop_table("trade_calendar")
    op.drop_index("ix_instrument_name", table_name="instrument")
    op.drop_index("ix_instrument_exchange", table_name="instrument")
    op.drop_index("ix_instrument_asset_type", table_name="instrument")
    op.drop_table("instrument")
