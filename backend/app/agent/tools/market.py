"""Real read-only PostgreSQL tools built on the existing DataQueryService."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.agent.tools.base import AgentTool, AgentToolContext, AgentToolError
from app.services.data_queries import DataQueryService


class InstrumentArgs(BaseModel):
    ts_code: str = Field(min_length=6, description="Tushare 标准证券代码，例如 600519.SH、000001.SZ")


class PriceArgs(BaseModel):
    ts_code: str = Field(min_length=6, description="Tushare 标准证券代码")
    start_date: date | None = Field(default=None, description="开始日期；默认结束日前 365 天")
    end_date: date | None = Field(default=None, description="结束日期；默认今天")
    adjust: Literal["none", "qfq", "hfq"] = Field(default="none", description="复权方式")
    as_of: datetime | None = Field(default=None, description="可选 point-in-time 时间上界")

    @model_validator(mode="after")
    def check_range(self):
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must not be after end_date")
        return self


class FinancialArgs(BaseModel):
    ts_code: str = Field(min_length=6, description="Tushare 标准证券代码")
    statement: Literal["income", "balance", "cash", "indicator"] = Field(description="报表类型")
    start_date: date | None = Field(default=None, description="报告期开始；默认结束日前 3 年")
    end_date: date | None = Field(default=None, description="报告期结束；默认今天")
    as_of: datetime | None = Field(default=None, description="可选 point-in-time 时间上界")

    @model_validator(mode="after")
    def check_range(self):
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must not be after end_date")
        return self


def _get_instrument(args: InstrumentArgs, context: AgentToolContext) -> dict:
    item = DataQueryService(context.session).get_instrument(args.ts_code)
    if item is None:
        raise AgentToolError(f"instrument not found: {args.ts_code}")
    return item


def _get_prices(args: PriceArgs, context: AgentToolContext) -> dict:
    end = args.end_date or date.today()
    start = args.start_date or end - timedelta(days=365)
    items = DataQueryService(context.session).get_prices(args.ts_code, start, end, args.adjust, args.as_of or context.as_of)
    return {"ts_code": args.ts_code.upper(), "adjust": args.adjust, "count": len(items), "items": items, "source": "postgresql"}


def _get_financial(args: FinancialArgs, context: AgentToolContext) -> dict:
    end = args.end_date or date.today()
    try:
        start = args.start_date or end.replace(year=end.year - 3)
    except ValueError:
        start = args.start_date or end.replace(year=end.year - 3, day=28)
    items = DataQueryService(context.session).get_financial(args.statement, args.ts_code, start, end, args.as_of or context.as_of)
    return {"ts_code": args.ts_code.upper(), "statement": args.statement, "count": len(items), "items": items, "source": "postgresql"}


def build_market_tools() -> tuple[AgentTool, ...]:
    return (
        AgentTool(
            name="get_instrument",
            title="证券主数据",
            description="按 Tushare 标准代码查询股票、基金或指数的基础信息。只读 PostgreSQL。",
            domain="metadata",
            args_model=InstrumentArgs,
            handler=_get_instrument,
        ),
        AgentTool(
            name="get_market_prices",
            title="证券日线行情",
            description="查询证券日线 OHLCV，支持不复权、前复权、后复权及 as_of 时间过滤。只读 PostgreSQL。",
            domain="market",
            args_model=PriceArgs,
            handler=_get_prices,
        ),
        AgentTool(
            name="get_financial_statement",
            title="财务报表",
            description="查询利润表、资产负债表、现金流量表或财务指标，支持 as_of 时间过滤。只读 PostgreSQL。",
            domain="financial",
            args_model=FinancialArgs,
            handler=_get_financial,
        ),
    )
