"""Add Shenwan industry classifications and dated constituent history.

Revision ID: 20270101_0007
Revises: 20261231_0006
Create Date: 2027-01-01
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20270101_0007"
down_revision = "20261231_0006"
branch_labels = None
depends_on = None

TABLE_COMMENTS = {
    "industry_classification": "申万行业分类目录：行业代码、名称、层级与分类版本",
    "industry_member_history": "申万行业历史成分：每只股票的纳入日期与剔除日期区间",
}

COLUMN_COMMENTS = {
    "industry_classification": {
        "index_code": "申万行业指数代码，例如 801010.SI", "industry_name": "申万行业名称",
        "level": "行业层级：L1 一级、L2 二级、L3 三级", "industry_code": "申万行业分类编码",
        "is_pub": "是否发布行业指数：1 发布、0 不发布", "parent_code": "上级行业分类编码",
        "src_version": "申万分类版本，例如 SW2021",
        "source": "数据来源标识，例如 tushare", "source_hash": "规范化源记录的 SHA-256 哈希，用于判断内容是否变化",
        "available_at": "保守可用时间（UTC）；历史查询只允许读取该时间不晚于 as_of 的记录",
        "ingested_at": "本条记录写入 Dovish 数据库的时间（UTC）", "updated_at": "本条记录最近一次被更新或覆盖的时间（UTC）",
    },
    "industry_member_history": {
        "l1_code": "申万一级行业指数代码，例如 801010.SI", "l3_code": "申万三级行业指数代码",
        "ts_code": "成分股票代码，例如 000001.SZ", "in_date": "纳入该申万行业成分的生效日期",
        "out_date": "剔除日期；当前仍有效时为 NULL", "l1_name": "申万一级行业名称",
        "l2_code": "申万二级行业指数代码", "l2_name": "申万二级行业名称", "l3_name": "申万三级行业名称",
        "name": "Tushare 返回的成分股票名称", "is_new": "是否仍为最新有效成分：Y 是、N 否",
        "src_version": "申万分类版本，例如 SW2021",
        "source": "数据来源标识，例如 tushare", "source_hash": "规范化源记录的 SHA-256 哈希，用于判断内容是否变化",
        "available_at": "保守可用时间（UTC）；历史查询只允许读取该时间不晚于 as_of 的记录",
        "ingested_at": "本条记录写入 Dovish 数据库的时间（UTC）", "updated_at": "本条记录最近一次被更新或覆盖的时间（UTC）",
    },
}


def _provenance_columns():
    return [
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "industry_classification",
        sa.Column("index_code", sa.String(length=24), nullable=False),
        sa.Column("industry_name", sa.String(length=128), nullable=False),
        sa.Column("level", sa.String(length=8), nullable=False),
        sa.Column("industry_code", sa.String(length=32), nullable=False),
        sa.Column("is_pub", sa.String(length=8), nullable=True),
        sa.Column("parent_code", sa.String(length=32), nullable=True),
        sa.Column("src_version", sa.String(length=16), nullable=False),
        *_provenance_columns(),
        sa.PrimaryKeyConstraint("index_code"),
    )
    op.create_index("ix_industry_classification_level", "industry_classification", ["level"], unique=False)
    op.create_table(
        "industry_member_history",
        sa.Column("l1_code", sa.String(length=24), nullable=False),
        sa.Column("l3_code", sa.String(length=24), nullable=False),
        sa.Column("ts_code", sa.String(length=24), nullable=False),
        sa.Column("in_date", sa.Date(), nullable=False),
        sa.Column("out_date", sa.Date(), nullable=True),
        sa.Column("l1_name", sa.String(length=128), nullable=False),
        sa.Column("l2_code", sa.String(length=24), nullable=False),
        sa.Column("l2_name", sa.String(length=128), nullable=False),
        sa.Column("l3_name", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("is_new", sa.String(length=1), nullable=False),
        sa.Column("src_version", sa.String(length=16), nullable=False),
        *_provenance_columns(),
        sa.PrimaryKeyConstraint("l1_code", "l3_code", "ts_code", "in_date"),
    )
    op.create_index("ix_industry_member_stock", "industry_member_history", ["ts_code"], unique=False)
    op.create_index("ix_industry_member_l1", "industry_member_history", ["l1_code"], unique=False)
    op.create_index("ix_industry_member_dates", "industry_member_history", ["in_date", "out_date"], unique=False)
    for table_name, table_comment in TABLE_COMMENTS.items():
        op.create_table_comment(table_name, table_comment)
        for column_name, comment in COLUMN_COMMENTS[table_name].items():
            op.alter_column(table_name, column_name, comment=comment, existing_comment=None)


def downgrade() -> None:
    for table_name in reversed(tuple(TABLE_COMMENTS)):
        for column_name, comment in reversed(tuple(COLUMN_COMMENTS[table_name].items())):
            op.alter_column(table_name, column_name, comment=None, existing_comment=comment)
        op.drop_table_comment(table_name, existing_comment=TABLE_COMMENTS[table_name])
    op.drop_index("ix_industry_member_dates", table_name="industry_member_history")
    op.drop_index("ix_industry_member_l1", table_name="industry_member_history")
    op.drop_index("ix_industry_member_stock", table_name="industry_member_history")
    op.drop_table("industry_member_history")
    op.drop_index("ix_industry_classification_level", table_name="industry_classification")
    op.drop_table("industry_classification")
