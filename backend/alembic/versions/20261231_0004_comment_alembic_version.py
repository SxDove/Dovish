"""Document Alembic's internal version table in Chinese.

Revision ID: 20261231_0004
Revises: 20261231_0003
Create Date: 2026-12-31
"""
from __future__ import annotations

from alembic import op

revision = "20261231_0004"
down_revision = "20261231_0003"
branch_labels = None
depends_on = None

TABLE_COMMENT = "Alembic 数据库迁移版本记录（框架内部表，请勿手工修改）"
COLUMN_COMMENT = "当前数据库已应用的最新迁移版本号"


def upgrade() -> None:
    op.create_table_comment("alembic_version", TABLE_COMMENT)
    op.alter_column("alembic_version", "version_num", comment=COLUMN_COMMENT, existing_comment=None)


def downgrade() -> None:
    op.alter_column("alembic_version", "version_num", comment=None, existing_comment=COLUMN_COMMENT)
    op.drop_table_comment("alembic_version", existing_comment=TABLE_COMMENT)
