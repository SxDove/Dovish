"""In-process registry for typed, auditable Agent tools."""
from __future__ import annotations

from typing import Any

from app.agent.contracts import ToolResult, ToolSpec
from app.agent.tools.base import AgentTool, AgentToolContext, AgentToolError
from app.agent.tools.market import build_market_tools
from app.agent.tools.research import build_research_tools


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, AgentTool] = {}

    def register(self, tool: AgentTool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"duplicate Agent tool: {tool.name}")
        self._tools[tool.name] = tool

    def specs(self) -> list[ToolSpec]:
        return [tool.spec for tool in self._tools.values()]

    def invoke(self, name: str, arguments: dict[str, Any], context: AgentToolContext) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            raise AgentToolError(f"unknown Agent tool: {name}")
        return tool.invoke(arguments, context)


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for tool in build_market_tools():
        registry.register(tool)
    for tool in build_research_tools():
        registry.register(tool)
    return registry
