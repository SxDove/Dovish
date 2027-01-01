"""Add persistent Agent sessions, runs, steps, tool audit and evidence.

Revision ID: 20270103_0012
Revises: 20270103_0011
Create Date: 2027-01-03
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20270103_0012"
down_revision = "20270103_0011"
branch_labels = None
depends_on = None

TABLE_COMMENTS = {
    "agent_session": "投研 Agent 会话：保存用户研究对话的标题、状态与时间",
    "agent_message": "投研 Agent 会话消息：保存用户输入与助手最终回答",
    "agent_run": "投研 Agent 单次运行：状态、模型、澄清断点与最终答案",
    "agent_step": "投研 Agent 运行步骤：模型决策、澄清、工具调用和回答时间线",
    "agent_tool_call": "投研 Agent 工具调用审计：白名单工具、参数、结果与错误",
    "agent_evidence": "投研 Agent 事实证据：每次成功工具调用产生的可追溯原始结果",
}


def _comments(table: str, values: list[tuple[str, str]]) -> None:
    op.create_table_comment(table, TABLE_COMMENTS[table])
    for column, comment in values:
        op.alter_column(table, column, comment=comment, existing_comment=None)


def upgrade() -> None:
    op.create_table(
        "agent_session",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False), sa.Column("title", sa.String(160), nullable=False),
        sa.Column("status", sa.String(16), server_default=sa.text("'active'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False), sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "agent_message",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False), sa.Column("session_id", sa.BigInteger(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False), sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["agent_session.id"], ondelete="CASCADE"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_message_session_created", "agent_message", ["session_id", "created_at"])
    op.create_table(
        "agent_run",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False), sa.Column("session_id", sa.BigInteger(), nullable=False),
        sa.Column("user_message_id", sa.BigInteger(), nullable=True), sa.Column("status", sa.String(24), server_default=sa.text("'running'"), nullable=False),
        sa.Column("model", sa.String(96), nullable=False), sa.Column("prompt_version", sa.String(32), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True), sa.Column("error", sa.Text(), nullable=True),
        sa.Column("checkpoint", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True), sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["agent_session.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_message_id"], ["agent_message.id"], ondelete="SET NULL"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_run_session_created", "agent_run", ["session_id", "created_at"])
    op.create_table(
        "agent_step",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False), sa.Column("run_id", sa.BigInteger(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False), sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("state", sa.String(24), server_default=sa.text("'done'"), nullable=False),
        sa.Column("input_summary", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("output_summary", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("elapsed_ms", sa.Integer(), nullable=True), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["agent_run.id"], ondelete="CASCADE"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_step_run_sequence", "agent_step", ["run_id", "sequence"])
    op.create_table(
        "agent_tool_call",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False), sa.Column("run_id", sa.BigInteger(), nullable=False),
        sa.Column("step_id", sa.BigInteger(), nullable=True), sa.Column("tool_name", sa.String(96), nullable=False),
        sa.Column("arguments", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("result_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True), sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True), sa.Column("elapsed_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["agent_run.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["step_id"], ["agent_step.id"], ondelete="SET NULL"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_tool_call_run_created", "agent_tool_call", ["run_id", "created_at"])
    op.create_table(
        "agent_evidence",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False), sa.Column("run_id", sa.BigInteger(), nullable=False),
        sa.Column("tool_call_id", sa.BigInteger(), nullable=False), sa.Column("source", sa.String(64), nullable=False),
        sa.Column("symbol", sa.String(24), nullable=True), sa.Column("field", sa.String(128), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False), sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["agent_run.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tool_call_id"], ["agent_tool_call.id"], ondelete="CASCADE"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_evidence_run_created", "agent_evidence", ["run_id", "created_at"])
    _comments("agent_session", [("id","会话自增主键"),("title","会话标题，默认取首条用户输入摘要"),("status","会话状态：active 活跃"),("created_at","会话创建时间（UTC）"),("updated_at","会话最近消息时间（UTC）")])
    _comments("agent_message", [("id","消息自增主键"),("session_id","所属会话主键"),("role","消息角色：user 用户、assistant 助手"),("content","消息正文"),("created_at","消息创建时间（UTC）")])
    _comments("agent_run", [("id","Agent 运行自增主键"),("session_id","所属会话主键"),("user_message_id","触发本次运行的用户消息主键"),("status","运行状态：running 执行中、waiting_user 等待澄清、success 成功、failed 失败"),("model","本次运行的模型标识"),("prompt_version","系统提示词版本"),("answer","最终回答正文"),("error","失败错误摘要"),("checkpoint","自研状态对象与模型消息检查点 JSON，用于同一 run 断点恢复"),("created_at","运行创建时间（UTC）"),("started_at","运行开始时间（UTC）"),("finished_at","运行结束时间（UTC）")])
    _comments("agent_step", [("id","步骤自增主键"),("run_id","所属运行主键"),("sequence","运行内步骤序号"),("kind","步骤类型：model、tool、clarify、answer、error"),("state","步骤状态"),("input_summary","步骤输入摘要 JSON"),("output_summary","步骤输出摘要 JSON"),("elapsed_ms","步骤耗时，毫秒"),("created_at","步骤创建时间（UTC）")])
    _comments("agent_tool_call", [("id","工具调用自增主键"),("run_id","所属运行主键"),("step_id","所属步骤主键"),("tool_name","白名单工具名称"),("arguments","工具参数字典 JSON"),("result_data","工具返回的结构化结果 JSON"),("ok","工具是否成功"),("error","工具错误摘要"),("elapsed_ms","工具耗时，毫秒"),("created_at","调用创建时间（UTC）")])
    _comments("agent_evidence", [("id","证据自增主键"),("run_id","所属运行主键"),("tool_call_id","来源工具调用主键"),("source","事实来源，例如 postgresql"),("symbol","证据对应证券代码"),("field","证据字段或工具名"),("value","原始证据值 JSON"),("observed_at","证据查询时间或业务时点"),("created_at","证据落库时间（UTC）")])


def downgrade() -> None:
    for table in reversed(tuple(TABLE_COMMENTS)):
        op.drop_table_comment(table, existing_comment=TABLE_COMMENTS[table])
    for table, index in (("agent_evidence","ix_agent_evidence_run_created"),("agent_tool_call","ix_agent_tool_call_run_created"),("agent_step","ix_agent_step_run_sequence"),("agent_run","ix_agent_run_session_created"),("agent_message","ix_agent_message_session_created")):
        op.drop_index(index, table_name=table)
    for table in ("agent_evidence","agent_tool_call","agent_step","agent_run","agent_message","agent_session"):
        op.drop_table(table)
