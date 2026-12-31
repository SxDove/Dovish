"""Tool context, execution errors and a provider-neutral AgentTool wrapper."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
import time
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.agent.contracts import ToolResult, ToolSpec


@dataclass
class AgentToolContext:
    session: Session
    as_of: datetime | None = None


class AgentToolError(RuntimeError):
    """Expected tool failure that can be returned to the runtime safely."""


class AgentTool:
    def __init__(
        self,
        *,
        name: str,
        title: str,
        description: str,
        domain: str,
        args_model: type[BaseModel],
        handler: Callable[[Any, AgentToolContext], Any],
        read_only: bool = True,
    ):
        self.name = name
        self.title = title
        self.description = description
        self.domain = domain
        self.args_model = args_model
        self.handler = handler
        self.read_only = read_only

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            title=self.title,
            description=self.description,
            domain=self.domain,
            read_only=self.read_only,
            input_schema=self.args_model.model_json_schema(),
        )

    def invoke(self, arguments: dict[str, Any], context: AgentToolContext) -> ToolResult:
        started = time.perf_counter()
        try:
            parsed = self.args_model.model_validate(arguments)
            data = self.handler(parsed, context)
            return ToolResult(tool=self.name, ok=True, data=data, elapsed_ms=round((time.perf_counter() - started) * 1000, 2))
        except (ValidationError, AgentToolError, ValueError) as exc:
            return ToolResult(tool=self.name, ok=False, error=str(exc), elapsed_ms=round((time.perf_counter() - started) * 1000, 2))
        except Exception as exc:
            return ToolResult(tool=self.name, ok=False, error=f"{type(exc).__name__}: {exc}", elapsed_ms=round((time.perf_counter() - started) * 1000, 2))
