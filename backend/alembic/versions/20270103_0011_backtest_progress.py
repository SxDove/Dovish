"""Add persisted date-level progress to backtest runs.

Revision ID: 20270103_0011
Revises: 20270102_0010
Create Date: 2027-01-03
"""
from alembic import op
import sqlalchemy as sa

revision = "20270103_0011"
down_revision = "20270102_0010"
branch_labels = None
depends_on = None

TABLE_COMMENT = "策略回测历史：关联不可变策略版本并保存参数、状态、指标与完整结果快照"
COLUMN_COMMENTS = {
    "total_days": "本次回测需要处理的交易日总数",
    "processed_days": "回测已经完成处理的交易日数量",
    "current_date": "回测当前推进到的模拟交易日",
    "progress_message": "回测进度说明：初始化、运行中、完成或失败",
}


def upgrade() -> None:
    op.add_column("backtest_run", sa.Column("total_days", sa.Integer(), nullable=True))
    op.add_column("backtest_run", sa.Column("processed_days", sa.Integer(), server_default=sa.text("0"), nullable=False))
    op.add_column("backtest_run", sa.Column("current_date", sa.Date(), nullable=True))
    op.add_column("backtest_run", sa.Column("progress_message", sa.Text(), nullable=True))
    for column, comment in COLUMN_COMMENTS.items():
        op.alter_column("backtest_run", column, comment=comment, existing_comment=None)
    # Old successful runs are complete even though their granular counters were
    # not recorded before this migration.
    op.execute("UPDATE backtest_run SET progress_message='历史回测已完成', processed_days=0 WHERE status='success'")
    op.execute("UPDATE backtest_run SET progress_message='历史回测失败' WHERE status='failed'")


def downgrade() -> None:
    for column, comment in reversed(tuple(COLUMN_COMMENTS.items())):
        op.alter_column("backtest_run", column, comment=None, existing_comment=comment)
    op.drop_column("backtest_run", "progress_message")
    op.drop_column("backtest_run", "current_date")
    op.drop_column("backtest_run", "processed_days")
    op.drop_column("backtest_run", "total_days")
