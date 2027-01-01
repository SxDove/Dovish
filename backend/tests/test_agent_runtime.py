from __future__ import annotations

import json

from app.agent.runtime import AgentRuntime
from app.agent.runtime_contracts import AgentResumeRequest, AgentRunRequest
from app.agent.tools.registry import ToolRegistry
from app.models.agent import AgentMessage, AgentRun, AgentSession, AgentStep, AgentToolCall


class FakeSession:
    def __init__(self):
        self.objects: list = []
        self.sequence = 0

    def add(self, obj):
        if obj not in self.objects:
            self.objects.append(obj)

    def flush(self):
        for obj in self.objects:
            if getattr(obj, "id", None) is None and not isinstance(obj, AgentMessage):
                self.sequence += 1
                obj.id = self.sequence
            elif isinstance(obj, AgentMessage) and not hasattr(obj, "_fake_id"):
                self.sequence += 1
                obj._fake_id = self.sequence

    def commit(self):
        self.flush()

    def refresh(self, _obj):
        return None

    def get(self, model, object_id):
        for obj in reversed(self.objects):
            if isinstance(obj, model):
                identity = getattr(obj, "id", None) if model is not AgentMessage else getattr(obj, "_fake_id", None)
                if identity == object_id:
                    return obj
        return None


class FakeLLM:
    model = "fake-deepseek"

    def __init__(self):
        self.calls = 0

    def complete(self, messages, _tools):
        self.calls += 1
        if self.calls == 1:
            args = {"questions": [{"id": "horizon", "question": "研究周期？", "options": [{"label": "1年"}, {"label": "3年"}]}]}
            return {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "request_user_input", "arguments": json.dumps(args, ensure_ascii=False)}}]}
        assert any(message.get("role") == "user" and "1年" in message.get("content", "") for message in messages)
        return {"role": "assistant", "content": "已按一年周期完成分析。"}


class FakeRuntime(AgentRuntime):
    def _session_messages(self, session_id):
        return [{"role": item.role, "content": item.content} for item in self.session.objects if isinstance(item, AgentMessage) and item.session_id == session_id]

    def run_detail(self, run_id):
        run = self.session.get(AgentRun, run_id)
        return {"run_id": run.id, "session_id": run.session_id, "status": run.status, "answer": run.answer, "error": run.error, "pending_questions": (run.checkpoint or {}).get("pending_questions") or [], "steps": [], "tool_calls": [], "evidence_count": 0, "messages": self._session_messages(run.session_id)}


def test_agent_clarification_pauses_and_resumes_same_run_and_session():
    session = FakeSession()
    llm = FakeLLM()
    runtime = FakeRuntime(session, registry=ToolRegistry(), llm=llm)
    waiting = runtime.create_run(AgentRunRequest(content="分析贵州茅台值不值得买"))
    assert waiting["status"] == "waiting_user"
    run_id, session_id = waiting["run_id"], waiting["session_id"]
    assert waiting["pending_questions"][0]["id"] == "horizon"
    assert waiting["pending_questions"][0]["options"] == [{"label": "1年", "value": "1年", "description": ""}, {"label": "3年", "value": "3年", "description": ""}]
    assert any(isinstance(item, AgentStep) and item.kind == "clarify" for item in session.objects)

    finished = runtime.resume_run(run_id, AgentResumeRequest(answers={"horizon": "1年"}))
    assert finished["status"] == "success" and finished["run_id"] == run_id and finished["session_id"] == session_id
    assert finished["answer"] == "已按一年周期完成分析。"
    assert llm.calls == 2
    assert len([item for item in session.objects if isinstance(item, AgentMessage)]) == 3


def test_formal_agent_routes_are_registered():
    from app.main import app

    paths = set(app.openapi()["paths"])
    assert {"/api/v1/agent/capabilities", "/api/v1/agent/runs", "/api/v1/agent/runs/{run_id}/resume", "/api/v1/agent/runs/{run_id}", "/api/v1/agent/sessions", "/api/v1/agent/sessions/{session_id}"} <= paths
