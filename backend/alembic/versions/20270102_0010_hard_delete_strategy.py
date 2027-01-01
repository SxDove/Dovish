"""Allow controlled hard deletion of a strategy aggregate.

Revision ID: 20270102_0010
Revises: 20270102_0008
Create Date: 2027-01-02
"""
from alembic import op

revision = "20270102_0010"
down_revision = "20270102_0008"
branch_labels = None
depends_on = None

ACTIVE_COMMENT = "策略状态：active 可用、archived 已归档"


def upgrade() -> None:
    op.alter_column("strategy", "status", comment=ACTIVE_COMMENT, existing_comment=ACTIVE_COMMENT)
    # UPDATE stays forbidden. DELETE is allowed only while the owning delete
    # service has set the transaction-local flag for an explicit parent purge.
    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_strategy_version_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                RAISE EXCEPTION 'strategy_version is append-only';
            END IF;
            IF current_setting('dovish.allow_strategy_purge', true) IS DISTINCT FROM 'on' THEN
                RAISE EXCEPTION 'strategy_version is append-only';
            END IF;
            RETURN OLD;
        END;
        $$
    """)


def downgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_strategy_version_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'strategy_version is append-only';
        END;
        $$
    """)
    op.alter_column("strategy", "status", comment=ACTIVE_COMMENT, existing_comment=ACTIVE_COMMENT)
