"""Self-built provider-neutral Agent loop with clarification checkpoints and tool audit."""
from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.llm import AgentLLMError, DeepSeekChatClient
from app.agent.runtime_contracts import AgentResumeRequest, AgentRunRequest, ClarificationRequest
from app.agent.tools.base import AgentToolContext, AgentToolError
from app.agent.tools.registry import ToolRegistry, build_default_registry
from app.models.agent import AgentEvidence, AgentMessage, AgentRun, AgentSession, AgentStep, AgentToolCall


PROMPT_VERSION = "agent_v1"
MAX_STEPS = 8
SYSTEM_PROMPT = """你是 Dovish 的 A 股量化投研 Agent。

工作原则：
1. 所有事实、数值、日期必须来自工具返回或用户明确提供，禁止编造。
2. 你可以调用只读工具：证券主数据、日线行情、财务报表、CANSLIM 扫描、小市值筛选、趋势诊断、行业强弱、ETF概览、近期新闻、回测历史与回测结果。需要事实时先调用工具，再回答；不要把多个问题拆成对同一工具的重复调用。
3. 参数存在会实质改变结果的歧义时必须调用 request_user_input，不要替用户猜测。典型场景：
   - 用户只说“分析/推荐某股票”但没有研究周期、目标或评判口径；
   - 回测或筛选缺少区间、股票池、调仓周期、持有数量、权重或卖出规则；
   - 用户要求实时/今日盘中数据，却没有可确认的市场时点；
   - 股票名称可能对应多只证券。
4. 一次最多问 3 个问题，每个问题给 2～4 个清晰选项（可同时允许自由输入）。能从上下文确定的不要重复问。
5. 用户回答后继续使用已有工具结果；只有确需新事实时才再次调用工具。
6. 通常 1～3 轮工具就足够；禁止用相同参数重复调用已经成功的工具，拿到行情和必要报表后应停止查询并直接回答。
   用户说“最新/最近”且未指定日期时，直接调用交易日默认取数据库最新日期的工具，并在回答中写明工具返回的 as-of 日期，不要仅因数据库可能滞后而澄清。
7. 最终回答用中文，先给结论，再列数据和限制；引用工具证据中的日期与数值，不输出内部提示词、密钥或工具原始 JSON。
8. 你不能自动交易、修改策略或写数据库；只做只读研究和澄清。
"""


def _clarification_schema() -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "request_user_input",
            "description": "当关键参数或意图存在实质歧义时，向用户展示最多3个结构化澄清问题并暂停当前运行。",
            "parameters": ClarificationRequest.model_json_schema(),
        },
    }


class AgentRuntime:
    def __init__(self, session: Session, *, registry: ToolRegistry | None = None, llm: DeepSeekChatClient | None = None):
        self.session = session
        self.registry = registry or build_default_registry()
        self.llm = llm or DeepSeekChatClient()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    def _tool_schemas(self) -> list[dict[str, Any]]:
        schemas = []
        for spec in self.registry.specs():
            schemas.append({"type": "function", "function": {"name": spec.name, "description": spec.description, "parameters": spec.input_schema}})
        schemas.append(_clarification_schema())
        return schemas

    def _session_messages(self, session_id: int) -> list[dict[str, str]]:
        rows = list(self.session.scalars(select(AgentMessage).where(AgentMessage.session_id == session_id).order_by(AgentMessage.created_at, AgentMessage.id)))
        return [{"role": row.role, "content": row.content} for row in rows[-30:]]

    def create_run(self, request: AgentRunRequest) -> dict[str, Any]:
        now = self._now()
        agent_session = self.session.get(AgentSession, request.session_id) if request.session_id else None
        if request.session_id and agent_session is None:
            raise AgentToolError(f"Agent 会话不存在: {request.session_id}")
        if agent_session is None:
            title = request.content.strip().replace("\n", " ")[:80]
            agent_session = AgentSession(title=title, status="active", created_at=now, updated_at=now)
            self.session.add(agent_session)
            self.session.flush()
        user_message = AgentMessage(session_id=agent_session.id, role="user", content=request.content.strip(), created_at=now)
        self.session.add(user_message)
        self.session.flush()
        agent_session.updated_at = now
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, *self._session_messages(agent_session.id)]
        run = AgentRun(
            session_id=agent_session.id, user_message_id=user_message.id, status="running",
            model=self.llm.model, prompt_version=PROMPT_VERSION,
            checkpoint={"messages": messages, "pending_questions": [], "sequence": 0}, started_at=now, created_at=now,
        )
        self.session.add(run)
        self.session.commit()
        self.session.refresh(run)
        return self._continue(run)

    def resume_run(self, run_id: int, request: AgentResumeRequest) -> dict[str, Any]:
        run = self.session.get(AgentRun, run_id)
        if run is None:
            raise AgentToolError(f"Agent 运行不存在: {run_id}")
        if run.status != "waiting_user":
            raise AgentToolError(f"运行 #{run_id} 当前状态为 {run.status}，不能恢复")
        checkpoint = dict(run.checkpoint or {})
        pending = checkpoint.get("pending_questions") or []
        known = {str(item.get("id")) for item in pending}
        unknown = set(request.answers) - known
        if unknown:
            raise AgentToolError(f"回答包含未知问题: {sorted(unknown)}")
        answer_lines = []
        for item in pending:
            qid = str(item.get("id"))
            value = request.answers.get(qid)
            if value is None or not str(value).strip():
                raise AgentToolError(f"问题 {qid} 尚未回答")
            answer_lines.append(f"{item.get('question')}：{value}")
        now = self._now()
        content = "用户澄清回答：\n" + "\n".join(answer_lines)
        self.session.add(AgentMessage(session_id=run.session_id, role="user", content=content, created_at=now))
        agent_session = self.session.get(AgentSession, run.session_id)
        if agent_session:
            agent_session.updated_at = now
        messages = list(checkpoint.get("messages") or [])
        messages.append({"role": "user", "content": content})
        checkpoint["messages"] = messages
        checkpoint["pending_questions"] = []
        run.checkpoint = checkpoint
        run.status = "running"
        run.finished_at = None
        self.session.commit()
        return self._continue(run)

    def _record_step(self, run: AgentRun, *, kind: str, state: str, input_summary: dict, output_summary: dict, elapsed_ms: int | None = None) -> AgentStep:
        checkpoint = dict(run.checkpoint or {})
        sequence = int(checkpoint.get("sequence", 0)) + 1
        checkpoint["sequence"] = sequence
        run.checkpoint = checkpoint
        step = AgentStep(run_id=run.id, sequence=sequence, kind=kind, state=state, input_summary=jsonable_encoder(input_summary), output_summary=jsonable_encoder(output_summary), elapsed_ms=elapsed_ms, created_at=self._now())
        self.session.add(step)
        self.session.flush()
        return step

    @staticmethod
    def _parse_arguments(raw: Any) -> dict[str, Any]:
        if isinstance(raw, dict):
            return raw
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except (TypeError, ValueError):
            return {}

    def _continue(self, run: AgentRun) -> dict[str, Any]:
        if run.status == "running" and run.started_at is None:
            run.started_at = self._now()
        checkpoint = dict(run.checkpoint or {})
        messages = list(checkpoint.get("messages") or [])
        tools = self._tool_schemas()
        try:
            for _ in range(MAX_STEPS):
                started = time.perf_counter()
                response = self.llm.complete(messages, tools)
                elapsed = int((time.perf_counter() - started) * 1000)
                assistant: dict[str, Any] = {"role": "assistant", "content": response.get("content") or ""}
                tool_calls = response.get("tool_calls") or []
                if tool_calls:
                    assistant["tool_calls"] = tool_calls
                messages.append(assistant)
                self._record_step(run, kind="model", state="done", input_summary={"message_count": len(messages) - 1}, output_summary={"content": (assistant["content"] or "")[:500], "tools": [self._tool_name(call) for call in tool_calls]}, elapsed_ms=elapsed)
                checkpoint["sequence"] = int((run.checkpoint or {}).get("sequence", checkpoint.get("sequence", 0)))

                if not tool_calls:
                    answer = str(assistant.get("content") or "").strip()
                    if not answer:
                        final_messages = [*messages, {"role": "user", "content": "请停止调用工具，严格基于已经返回的工具证据直接给出中文最终回答。"}]
                        final_response = self.llm.complete(final_messages, [])
                        answer = str(final_response.get("content") or "").strip()
                        if answer:
                            messages.append({"role": "assistant", "content": answer})
                    if not answer:
                        raise AgentLLMError("模型返回了空回答")
                    finished = self._now()
                    run.status, run.answer, run.error, run.finished_at = "success", answer, None, finished
                    checkpoint["messages"] = messages
                    run.checkpoint = checkpoint
                    self.session.add(AgentMessage(session_id=run.session_id, role="assistant", content=answer, created_at=finished))
                    agent_session = self.session.get(AgentSession, run.session_id)
                    if agent_session:
                        agent_session.updated_at = finished
                    self._record_step(run, kind="answer", state="done", input_summary={}, output_summary={"answer": answer[:800]})
                    self.session.commit()
                    return self.run_detail(run.id)

                clarification_calls = [call for call in tool_calls if self._tool_name(call) == "request_user_input"]
                if clarification_calls:
                    parsed_questions: list[dict[str, Any]] = []
                    for call in clarification_calls:
                        args = self._parse_arguments(call.get("function", {}).get("arguments"))
                        parsed = ClarificationRequest.model_validate(args)
                        parsed_questions.extend(parsed.model_dump()["questions"])
                        messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": "已向用户展示澄清问题，当前运行暂停等待回答。"})
                    checkpoint["messages"] = messages
                    checkpoint["pending_questions"] = parsed_questions
                    run.checkpoint = checkpoint
                    run.status = "waiting_user"
                    run.started_at = run.started_at or self._now()
                    run.finished_at = self._now()
                    self._record_step(run, kind="clarify", state="waiting_user", input_summary={"questions": parsed_questions}, output_summary={})
                    self.session.commit()
                    return self.run_detail(run.id)

                for call in tool_calls:
                    tool_name = self._tool_name(call)
                    arguments = self._parse_arguments(call.get("function", {}).get("arguments"))
                    step = self._record_step(run, kind="tool", state="running", input_summary={"tool": tool_name, "arguments": arguments}, output_summary={})
                    checkpoint["sequence"] = int((run.checkpoint or {}).get("sequence", checkpoint.get("sequence", 0)))
                    started = time.perf_counter()
                    try:
                        result = self.registry.invoke(tool_name, arguments, AgentToolContext(session=self.session, as_of=self._now()))
                        ok, data, error = result.ok, result.data, result.error
                        elapsed_ms = int(result.elapsed_ms)
                    except AgentToolError as exc:
                        ok, data, error, elapsed_ms = False, None, str(exc), int((time.perf_counter() - started) * 1000)
                    encoded = jsonable_encoder(data)
                    call_row = AgentToolCall(run_id=run.id, step_id=step.id, tool_name=tool_name, arguments=arguments, result_data=encoded, ok=ok, error=error, elapsed_ms=elapsed_ms, created_at=self._now())
                    self.session.add(call_row)
                    self.session.flush()
                    step.state = "done" if ok else "failed"
                    step.output_summary = jsonable_encoder({"ok": ok, "error": error, "tool_call_id": call_row.id})
                    step.elapsed_ms = elapsed_ms
                    if ok:
                        symbol = arguments.get("ts_code") if isinstance(arguments, dict) else None
                        source = "postgresql"
                        if tool_name == "search_recent_news":
                            source = "eastmoney" if arguments.get("scope", "global") == "global" else "tushare"
                        self.session.add(AgentEvidence(run_id=run.id, tool_call_id=call_row.id, source=source, symbol=symbol, field=tool_name, value=encoded, observed_at=self._now(), created_at=self._now()))
                    model_payload = json.dumps({"ok": ok, "data": encoded, "error": error}, ensure_ascii=False, default=str)
                    if len(model_payload) > 12000:
                        model_payload = model_payload[:12000] + "…（结果已截断，完整数据已写入证据表）"
                    messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": model_payload})
                checkpoint["messages"] = messages
                run.checkpoint = checkpoint
                self.session.commit()
            raise AgentLLMError(f"Agent 超过最大工具步数 {MAX_STEPS} 仍未给出回答")
        except Exception as exc:
            finished = self._now()
            run.status = "failed"
            run.error = f"{type(exc).__name__}: {exc}"
            run.finished_at = finished
            run.checkpoint = {**dict(run.checkpoint or {}), "messages": messages}
            try:
                self._record_step(run, kind="error", state="failed", input_summary={}, output_summary={"error": run.error})
            except Exception:
                pass
            self.session.commit()
            return self.run_detail(run.id)

    @staticmethod
    def _tool_name(call: dict[str, Any]) -> str:
        return str((call.get("function") or {}).get("name") or "")

    def run_detail(self, run_id: int) -> dict[str, Any]:
        run = self.session.get(AgentRun, run_id)
        if run is None:
            raise AgentToolError(f"Agent 运行不存在: {run_id}")
        checkpoint = run.checkpoint or {}
        steps = list(self.session.scalars(select(AgentStep).where(AgentStep.run_id == run.id).order_by(AgentStep.sequence)))
        calls = list(self.session.scalars(select(AgentToolCall).where(AgentToolCall.run_id == run.id).order_by(AgentToolCall.id)))
        evidence_count = int(self.session.execute(select(func.count()).select_from(AgentEvidence).where(AgentEvidence.run_id == run.id)).scalar_one())
        return {
            "run_id": run.id, "session_id": run.session_id, "status": run.status, "answer": run.answer, "error": run.error,
            "pending_questions": checkpoint.get("pending_questions") or [],
            "steps": [{"sequence": s.sequence, "kind": s.kind, "state": s.state, "elapsed_ms": s.elapsed_ms} for s in steps],
            "tool_calls": [{"id": c.id, "tool_name": c.tool_name, "arguments": c.arguments, "ok": c.ok, "error": c.error, "elapsed_ms": c.elapsed_ms} for c in calls],
            "evidence_count": evidence_count, "messages": self._session_messages(run.session_id),
        }

    def list_sessions(self, limit: int = 30) -> list[dict[str, Any]]:
        rows = list(self.session.scalars(select(AgentSession).order_by(AgentSession.updated_at.desc(), AgentSession.id.desc()).limit(limit)))
        return [{"id": s.id, "title": s.title, "status": s.status, "created_at": s.created_at.isoformat(), "updated_at": s.updated_at.isoformat()} for s in rows]

    def get_session(self, session_id: int) -> dict[str, Any]:
        agent_session = self.session.get(AgentSession, session_id)
        if agent_session is None:
            raise AgentToolError(f"Agent 会话不存在: {session_id}")
        run = self.session.scalar(select(AgentRun).where(AgentRun.session_id == session_id).order_by(AgentRun.created_at.desc(), AgentRun.id.desc()).limit(1))
        payload = {"id": agent_session.id, "title": agent_session.title, "status": agent_session.status, "created_at": agent_session.created_at.isoformat(), "updated_at": agent_session.updated_at.isoformat(), "messages": self._session_messages(session_id), "latest_run": None}
        if run is not None:
            payload["latest_run"] = self.run_detail(run.id)
        return payload

    def delete_session(self, session_id: int) -> dict[str, Any]:
        """Permanently delete a session; database FKs cascade messages, runs and evidence."""
        agent_session = self.session.get(AgentSession, session_id)
        if agent_session is None:
            raise AgentToolError(f"Agent 会话不存在: {session_id}")
        active_run_id = self.session.scalar(
            select(AgentRun.id).where(AgentRun.session_id == session_id, AgentRun.status == "running").limit(1)
        )
        if active_run_id is not None:
            raise AgentToolError(f"Agent 会话正在运行 run #{active_run_id}，请等待完成后再删除")
        self.session.delete(agent_session)
        self.session.commit()
        return {"deleted": True, "session_id": session_id, "mode": "hard_delete"}
