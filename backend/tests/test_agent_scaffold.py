from __future__ import annotations

from pydantic import BaseModel, Field

from app.agent.tools.base import AgentTool, AgentToolContext, AgentToolError
from app.agent.tools.registry import ToolRegistry, build_default_registry


class _EchoArgs(BaseModel):
    value: int = Field(ge=1)


def test_default_registry_exposes_typed_read_only_tools():
    registry = build_default_registry()
    specs = {item.name: item for item in registry.specs()}
    assert set(specs) == {
        "get_instrument", "get_market_prices", "get_financial_statement", "run_canslim_screen",
        "run_smallcap_screen", "analyze_trend_stock", "rank_industry_strength", "get_etf_overview",
        "search_recent_news", "list_backtest_runs", "get_backtest_result",
    }
    assert all(item.read_only for item in specs.values())
    assert all(item.input_schema.get("type") == "object" for item in specs.values())
    assert "ts_code" in specs["get_market_prices"].input_schema["properties"]
    assert "adjust" in specs["get_market_prices"].input_schema["properties"]


def test_registry_invokes_tool_and_returns_structured_errors():
    registry = ToolRegistry()
    registry.register(AgentTool(
        name="echo", title="Echo", description="test", domain="test", args_model=_EchoArgs,
        handler=lambda args, context: {"doubled": args.value * 2},
    ))
    context = AgentToolContext(session=None)  # type: ignore[arg-type]
    result = registry.invoke("echo", {"value": 4}, context)
    assert result.ok and result.data == {"doubled": 8}
    invalid = registry.invoke("echo", {"value": 0}, context)
    assert not invalid.ok and invalid.error and "greater_than_equal" in invalid.error
    try:
        registry.invoke("missing", {}, context)
    except AgentToolError as exc:
        assert "unknown Agent tool" in str(exc)
    else:
        raise AssertionError("unknown tool must fail explicitly")
