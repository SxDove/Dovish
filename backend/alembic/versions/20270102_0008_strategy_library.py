"""Add strategy library, immutable code versions and backtest history.

Revision ID: 20270102_0008
Revises: 20270101_0007
Create Date: 2027-01-02
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20270102_0008"
down_revision = "20270101_0007"
branch_labels = None
depends_on = None


TABLE_COMMENTS = {
    "strategy": "用户策略库：策略名称、说明、标签与生命周期状态",
    "strategy_version": "不可变策略版本：每次代码提交保存独立源码与 SHA-256，不覆盖历史版本",
    "backtest_run": "策略回测历史：关联不可变策略版本并保存参数、状态、指标与完整结果快照",
}

COLUMN_COMMENTS = {
    "strategy": {
        "id": "策略自增主键",
        "name": "策略名称，在项目内唯一",
        "description": "策略说明、研究假设与适用场景",
        "tags": "策略标签 JSON 数组，例如动量、低估值、周频",
        "status": "策略状态：active 可用、archived 已归档",
        "created_at": "策略创建时间（UTC）",
        "updated_at": "策略元数据或最新版本最近更新时间（UTC）",
    },
    "strategy_version": {
        "id": "策略版本自增主键",
        "strategy_id": "所属策略主键",
        "version_no": "同一策略内单调递增的版本号，从 1 开始",
        "code": "该版本不可变的完整 Python 策略代码",
        "code_sha256": "策略代码 UTF-8 原文的 SHA-256，用于校验版本完整性",
        "change_note": "本次版本修改说明",
        "source": "版本来源：manual 手工编写、agent 由 Agent 生成",
        "sdk_version": "保存该代码时对应的 Dovish 策略 API 版本",
        "created_at": "版本创建时间（UTC）",
    },
    "backtest_run": {
        "id": "回测运行自增主键",
        "strategy_id": "回测所属策略主键",
        "strategy_version_id": "本次回测使用的不可变策略版本主键",
        "status": "回测状态：running 执行中、success 成功、failed 失败",
        "engine_version": "执行该次回测的 Dovish 引擎版本",
        "start_date": "用户请求的回测开始日期",
        "end_date": "用户请求的回测结束日期",
        "data_start": "实际参与回测的首个交易日",
        "data_end": "实际参与回测的最后交易日",
        "initial_capital": "初始资金，单位：元",
        "request_params": "回测配置 JSON：手续费、印花税、滑点、成交比例、基准等，不含策略源码",
        "metrics": "成功回测的绩效指标 JSON，供历史列表和策略比较直接读取",
        "result_payload": "成功回测的完整结果快照 JSON：净值、交易、委托、持仓、日志与假设",
        "error_message": "回测失败时的结构化错误摘要；成功时为空",
        "duration_ms": "回测执行耗时，单位：毫秒",
        "created_at": "本次回测创建时间（UTC）",
        "finished_at": "本次回测结束时间（UTC）；running 状态为空",
    },
}


def _apply_comments() -> None:
    for table_name, table_comment in TABLE_COMMENTS.items():
        op.create_table_comment(table_name, table_comment)
        for column_name, comment in COLUMN_COMMENTS[table_name].items():
            op.alter_column(table_name, column_name, comment=comment, existing_comment=None)


def upgrade() -> None:
    op.create_table(
        "strategy",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("tags", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'active'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_strategy_status_updated", "strategy", ["status", "updated_at"], unique=False)

    op.create_table(
        "strategy_version",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("strategy_id", sa.BigInteger(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("code_sha256", sa.String(length=64), nullable=False),
        sa.Column("change_note", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("source", sa.String(length=16), server_default=sa.text("'manual'"), nullable=False),
        sa.Column("sdk_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["strategy_id"], ["strategy.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("strategy_id", "version_no", name="uq_strategy_version_number"),
    )
    op.create_index("ix_strategy_version_strategy_created", "strategy_version", ["strategy_id", "created_at"], unique=False)

    op.create_table(
        "backtest_run",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("strategy_id", sa.BigInteger(), nullable=False),
        sa.Column("strategy_version_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'running'"), nullable=False),
        sa.Column("engine_version", sa.String(length=32), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("data_start", sa.Date(), nullable=True),
        sa.Column("data_end", sa.Date(), nullable=True),
        sa.Column("initial_capital", sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column("request_params", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("result_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["strategy_id"], ["strategy.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["strategy_version_id"], ["strategy_version.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_backtest_run_strategy_created", "backtest_run", ["strategy_id", "created_at"], unique=False)
    op.create_index("ix_backtest_run_version_created", "backtest_run", ["strategy_version_id", "created_at"], unique=False)
    op.create_index("ix_backtest_run_status_created", "backtest_run", ["status", "created_at"], unique=False)

    _apply_comments()
    op.execute("""
        CREATE FUNCTION prevent_strategy_version_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'strategy_version is append-only';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER trg_strategy_version_immutable
        BEFORE UPDATE OR DELETE ON strategy_version
        FOR EACH ROW EXECUTE FUNCTION prevent_strategy_version_mutation()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_strategy_version_immutable ON strategy_version")
    op.execute("DROP FUNCTION IF EXISTS prevent_strategy_version_mutation()")
    for table_name in reversed(tuple(TABLE_COMMENTS)):
        for column_name, comment in reversed(tuple(COLUMN_COMMENTS[table_name].items())):
            op.alter_column(table_name, column_name, comment=None, existing_comment=comment)
        op.drop_table_comment(table_name, existing_comment=TABLE_COMMENTS[table_name])
    op.drop_index("ix_backtest_run_status_created", table_name="backtest_run")
    op.drop_index("ix_backtest_run_version_created", table_name="backtest_run")
    op.drop_index("ix_backtest_run_strategy_created", table_name="backtest_run")
    op.drop_table("backtest_run")
    op.drop_index("ix_strategy_version_strategy_created", table_name="strategy_version")
    op.drop_table("strategy_version")
    op.drop_index("ix_strategy_status_updated", table_name="strategy")
    op.drop_table("strategy")
