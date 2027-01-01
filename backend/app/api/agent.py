"""Formal Agent capabilities, sessions, runs and clarification resume endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.agent import FRAMEWORK_VERSION
from app.agent.contracts import AgentCapabilities, ToolSpec
from app.agent.runtime import AgentRuntime
from app.agent.runtime_contracts import AgentResumeRequest, AgentRunRequest, AgentRunResponse, ClarificationRequest
from app.agent.tools.base import AgentToolError
from app.agent.tools.registry import build_default_registry
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/agent", tags=["agent"])


def _runtime(db: Session = Depends(get_db)) -> AgentRuntime:
    return AgentRuntime(db)


@router.get("/capabilities", response_model=AgentCapabilities)
def agent_capabilities():
    registry = build_default_registry()
    tools = registry.specs() + [ToolSpec(
        name="request_user_input", title="结构化澄清",
        description="当关键参数或意图存在实质歧义时向用户提问，并暂停当前运行等待恢复。",
        domain="agent_control", read_only=True, input_schema=ClarificationRequest.model_json_schema(),
    )]
    return AgentCapabilities(
        name="Dovish Research Agent", framework_version=FRAMEWORK_VERSION, status="runtime_ready", runtime_connected=True,
        principles=[
            "facts only from typed read-only tools and PostgreSQL evidence",
            "material ambiguity pauses the same run as waiting_user",
            "clarification answers resume the same checkpoint and run_id",
            "tool calls, steps and evidence are persisted and auditable",
            "no automatic trading or strategy writes",
        ], tools=tools,
    )


@router.post("/runs", response_model=AgentRunResponse)
def create_agent_run(request: AgentRunRequest, runtime: AgentRuntime = Depends(_runtime)):
    try:
        return runtime.create_run(request)
    except AgentToolError as exc:
        raise HTTPException(404 if "不存在" in str(exc) else 409, str(exc)) from exc


@router.post("/runs/{run_id}/resume", response_model=AgentRunResponse)
def resume_agent_run(run_id: int, request: AgentResumeRequest, runtime: AgentRuntime = Depends(_runtime)):
    try:
        return runtime.resume_run(run_id, request)
    except AgentToolError as exc:
        raise HTTPException(404 if "不存在" in str(exc) else 409, str(exc)) from exc


@router.get("/runs/{run_id}", response_model=AgentRunResponse)
def get_agent_run(run_id: int, runtime: AgentRuntime = Depends(_runtime)):
    try:
        return runtime.run_detail(run_id)
    except AgentToolError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/sessions")
def list_agent_sessions(limit: int = Query(30, ge=1, le=100), runtime: AgentRuntime = Depends(_runtime)):
    items = runtime.list_sessions(limit)
    return {"count": len(items), "items": items}


@router.get("/sessions/{session_id}")
def get_agent_session(session_id: int, runtime: AgentRuntime = Depends(_runtime)):
    try:
        return runtime.get_session(session_id)
    except AgentToolError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.delete("/sessions/{session_id}")
def delete_agent_session(session_id: int, runtime: AgentRuntime = Depends(_runtime)):
    try:
        return runtime.delete_session(session_id)
    except AgentToolError as exc:
        raise HTTPException(404 if "不存在" in str(exc) else 409, str(exc)) from exc
