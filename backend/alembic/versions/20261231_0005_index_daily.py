"""Add index_daily and comments for equal-weight market benchmark.

Revision ID: 20261231_0005
Revises: 20261231_0004
Create Date: 2026-12-31
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261231_0005"
down_revision = "20261231_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'index_daily',
        sa.Column('ts_code', sa.String(length=24), nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False),
        sa.Column('open_points', sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column('high_points', sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column('low_points', sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column('close_points', sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column('prev_close_points', sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column('change_points', sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column('price_change_pct', sa.Numeric(precision=16, scale=6), nullable=True),
        sa.Column('volume_shares', sa.Numeric(precision=28, scale=4), nullable=True),
        sa.Column('amount_cny', sa.Numeric(precision=28, scale=4), nullable=True),
        sa.Column('source', sa.String(length=32), nullable=False),
        sa.Column('source_hash', sa.String(length=64), nullable=False),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ingested_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('ts_code', 'trade_date'),
    )
    op.create_index('ix_index_daily_trade_date', 'index_daily', ['trade_date'], unique=False)
    op.create_table_comment('index_daily', '指数日线行情：用于市场宽度和大盘趋势基准，目前存全指等权 932535.CSI')
    op.alter_column('index_daily', 'ts_code', comment='指数代码，目前重点基准为 932535.CSI 全指等权', existing_comment=None)
    op.alter_column('index_daily', 'trade_date', comment='指数行情交易日期', existing_comment=None)
    op.alter_column('index_daily', 'open_points', comment='开盘点位，单位：点', existing_comment=None)
    op.alter_column('index_daily', 'high_points', comment='最高点位，单位：点', existing_comment=None)
    op.alter_column('index_daily', 'low_points', comment='最低点位，单位：点', existing_comment=None)
    op.alter_column('index_daily', 'close_points', comment='收盘点位，单位：点；全指等权用于市场宽度 MA10 判断', existing_comment=None)
    op.alter_column('index_daily', 'prev_close_points', comment='前收盘点位，单位：点', existing_comment=None)
    op.alter_column('index_daily', 'change_points', comment='相对前收盘的涨跌点数', existing_comment=None)
    op.alter_column('index_daily', 'price_change_pct', comment='指数涨跌幅，单位：百分点', existing_comment=None)
    op.alter_column('index_daily', 'volume_shares', comment='成交量，按源单位换算为股；指数可能为空', existing_comment=None)
    op.alter_column('index_daily', 'amount_cny', comment='成交额，换算为元；指数可能为空', existing_comment=None)
    op.alter_column('index_daily', 'source', comment='数据来源标识，例如 tushare', existing_comment=None)
    op.alter_column('index_daily', 'source_hash', comment='规范化源记录的 SHA-256 哈希，用于判断内容是否变化', existing_comment=None)
    op.alter_column('index_daily', 'available_at', comment='保守可用时间（UTC）；历史查询只允许读取该时间不晚于 as_of 的记录', existing_comment=None)
    op.alter_column('index_daily', 'ingested_at', comment='本条记录写入 Dovish 数据库的时间（UTC）', existing_comment=None)
    op.alter_column('index_daily', 'updated_at', comment='本条记录最近一次被更新或覆盖的时间（UTC）', existing_comment=None)


def downgrade() -> None:
    op.alter_column('index_daily', 'updated_at', comment=None, existing_comment='本条记录最近一次被更新或覆盖的时间（UTC）')
    op.alter_column('index_daily', 'ingested_at', comment=None, existing_comment='本条记录写入 Dovish 数据库的时间（UTC）')
    op.alter_column('index_daily', 'available_at', comment=None, existing_comment='保守可用时间（UTC）；历史查询只允许读取该时间不晚于 as_of 的记录')
    op.alter_column('index_daily', 'source_hash', comment=None, existing_comment='规范化源记录的 SHA-256 哈希，用于判断内容是否变化')
    op.alter_column('index_daily', 'source', comment=None, existing_comment='数据来源标识，例如 tushare')
    op.alter_column('index_daily', 'amount_cny', comment=None, existing_comment='成交额，换算为元；指数可能为空')
    op.alter_column('index_daily', 'volume_shares', comment=None, existing_comment='成交量，按源单位换算为股；指数可能为空')
    op.alter_column('index_daily', 'price_change_pct', comment=None, existing_comment='指数涨跌幅，单位：百分点')
    op.alter_column('index_daily', 'change_points', comment=None, existing_comment='相对前收盘的涨跌点数')
    op.alter_column('index_daily', 'prev_close_points', comment=None, existing_comment='前收盘点位，单位：点')
    op.alter_column('index_daily', 'close_points', comment=None, existing_comment='收盘点位，单位：点；全指等权用于市场宽度 MA10 判断')
    op.alter_column('index_daily', 'low_points', comment=None, existing_comment='最低点位，单位：点')
    op.alter_column('index_daily', 'high_points', comment=None, existing_comment='最高点位，单位：点')
    op.alter_column('index_daily', 'open_points', comment=None, existing_comment='开盘点位，单位：点')
    op.alter_column('index_daily', 'trade_date', comment=None, existing_comment='指数行情交易日期')
    op.alter_column('index_daily', 'ts_code', comment=None, existing_comment='指数代码，目前重点基准为 932535.CSI 全指等权')
    op.drop_table_comment('index_daily', existing_comment='指数日线行情：用于市场宽度和大盘趋势基准，目前存全指等权 932535.CSI')
    op.drop_index('ix_index_daily_trade_date', table_name='index_daily')
    op.drop_table('index_daily')
