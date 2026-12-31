"""Add etf_daily market table and Chinese metadata comments.

Revision ID: 20261231_0006
Revises: 20261231_0005
Create Date: 2026-12-31
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261231_0006"
down_revision = "20261231_0005"
branch_labels = None
depends_on = None

TABLE_COMMENT = "ETF与LOF日线行情：未复权价格、成交量和成交额，供板块总览使用"
COLUMN_COMMENTS = {
    "ts_code": "基金代码，如 518880.SH、159980.SZ",
    "trade_date": "基金交易日期",
    "open_price_cny": "开盘价，单位：元（未复权）",
    "high_price_cny": "最高价，单位：元（未复权）",
    "low_price_cny": "最低价，单位：元（未复权）",
    "close_price_cny": "收盘价，单位：元（未复权）",
    "prev_close_price_cny": "前收盘价，单位：元（未复权）",
    "price_change_cny": "相对前收盘价的涨跌额，单位：元",
    "price_change_pct": "涨跌幅，单位：百分点；例如 1.23 表示上涨 1.23%",
    "volume_shares": "成交量，已从 Tushare 的“手”乘以 100 换算为股",
    "amount_cny": "成交额，已从 Tushare 的“千元”乘以 1000 换算为元",
    "source": "数据来源标识，例如 tushare",
    "source_hash": "规范化源记录的 SHA-256 哈希，用于判断内容是否变化",
    "available_at": "保守可用时间（UTC）；历史查询只允许读取该时间不晚于 as_of 的记录",
    "ingested_at": "本条记录写入 Dovish 数据库的时间（UTC）",
    "updated_at": "本条记录最近一次被更新或覆盖的时间（UTC）",
}


def upgrade() -> None:
    op.create_table(
        "etf_daily",
        sa.Column("ts_code", sa.String(length=24), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("open_price_cny", sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column("high_price_cny", sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column("low_price_cny", sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column("close_price_cny", sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column("prev_close_price_cny", sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column("price_change_cny", sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column("price_change_pct", sa.Numeric(precision=16, scale=6), nullable=True),
        sa.Column("volume_shares", sa.Numeric(precision=28, scale=4), nullable=True),
        sa.Column("amount_cny", sa.Numeric(precision=28, scale=4), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("ts_code", "trade_date"),
    )
    op.create_index("ix_etf_daily_trade_date", "etf_daily", ["trade_date"], unique=False)
    op.create_table_comment("etf_daily", TABLE_COMMENT)
    for column_name, comment in COLUMN_COMMENTS.items():
        op.alter_column("etf_daily", column_name, comment=comment, existing_comment=None)


def downgrade() -> None:
    for column_name, comment in reversed(COLUMN_COMMENTS.items()):
        op.alter_column("etf_daily", column_name, comment=None, existing_comment=comment)
    op.drop_table_comment("etf_daily", existing_comment=TABLE_COMMENT)
    op.drop_index("ix_etf_daily_trade_date", table_name="etf_daily")
    op.drop_table("etf_daily")
