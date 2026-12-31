"""Typed contracts shared by Agent tools and the future runtime."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ToolSpec(BaseModel):
    name: str
    title: str
    description: str
    domain: str
    read_only: bool = True
    input_schema: dict[str, Any]


class ToolResult(BaseModel):
    tool: str
    ok: bool
    data: Any = None
    error: str | None = None
    elapsed_ms: float = Field(ge=0)


class AgentCapabilities(BaseModel):
    name: str
    framework_version: str
    status: str
    runtime_connected: bool
    principles: list[str]
    tools: list[ToolSpec]
