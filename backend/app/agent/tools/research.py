"""Typed read-only research tools wrapping existing Dovish services."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agent.tools.base import AgentTool, AgentToolContext
from app.services.backtest_library import BacktestLibraryService
from app.services.news import news_service
from app.services.screening.canslim import CanslimScreeningService
from app.services.screening.etf import EtfScreeningService
from app.services.screening.smallcap import SmallcapScreeningService
from app.services.screening.trend import TrendScreeningService


class CanslimArgs(BaseModel):
    trade_date: date | None = Field(default=None, description="交易日；默认数据库最新交易日")
    min_score: int = Field(default=5, ge=0, le=8, description="最低八维评分")
    all_dims_pass: bool = Field(default=False, description="是否只保留八个维度全部通过的股票")
    limit: int = Field(default=10, ge=1, le=30, description="最多返回股票数")


class SmallcapArgs(BaseModel):
    trade_date: date | None = None
    mv_min: float = Field(default=10.0, ge=0, le=10000, description="总市值下限，亿元")
    mv_max: float = Field(default=100.0, gt=0, le=100000, description="总市值上限，亿元")
    price_max: float = Field(default=10.0, gt=0, description="股价上限，元")
    revenue_min: float = Field(default=1.0, ge=0, description="营业收入下限，亿元")
    max_fetch: int = Field(default=600, ge=1, le=6000)
    limit: int = Field(default=10, ge=1, le=50, description="最多返回股票数")


class TrendArgs(BaseModel):
    ts_code: str = Field(min_length=6, description="证券代码，如 600519.SH")
    trade_date: date | None = None


class IndustryArgs(BaseModel):
    trade_date: date | None = None
    limit: int = Field(default=10, ge=1, le=31)


class EtfArgs(BaseModel):
    trade_date: date | None = None
    sort_by: Literal["change_pct", "gain_5d", "gain_10d", "gain_20d"] = "gain_5d"
    limit: int = Field(default=10, ge=1, le=50)


class NewsArgs(BaseModel):
    scope: Literal["global", "stock"] = Field(default="global", description="global=近期财经快讯，stock=近3日个股新闻")
    ts_code: str | None = Field(default=None, description="stock 模式必填，如 600519.SH")
    stock_name: str = ""
    query: str = Field(default="", max_length=64, description="global 模式可选关键词过滤")
    category: str = Field(default="", description="global 模式分类，如 股票/基金/全球")
    limit: int = Field(default=10, ge=1, le=30)


class BacktestListArgs(BaseModel):
    strategy_id: int | None = Field(default=None, gt=0)
    status: Literal["running", "success", "failed"] | None = None
    limit: int = Field(default=10, ge=1, le=50)


class BacktestResultArgs(BaseModel):
    run_id: int = Field(gt=0)


def _last(value: Any) -> Any:
    return value[-1] if isinstance(value, list) and value else None


def _snippet(value: Any, length: int) -> str:
    return str(value or "")[:length]


_DIMENSIONS = ("C", "A", "N", "S", "L", "I", "G", "M")
_BACKTEST_METRICS = (
    "cumulative_return_pct", "annualized_return_pct", "max_drawdown_pct", "sharpe_ratio",
    "calmar_ratio", "daily_win_rate_pct", "alpha_annual_pct", "beta", "turnover_annual_x",
    "trade_count", "order_count", "rejected_order_count",
)


def _compact_metrics(value: Any) -> dict[str, Any]:
    metrics = value if isinstance(value, dict) else {}
    return {key: metrics.get(key) for key in _BACKTEST_METRICS if key in metrics}


def _canslim(args: CanslimArgs, context: AgentToolContext) -> dict:
    result = CanslimScreeningService(context.session).screen(trade_date=args.trade_date, min_score=args.min_score)
    meta = result.get("meta", {})
    candidates = [item for item in result.get("stocks", []) if item.get("ts_code")]
    if args.all_dims_pass:
        candidates = [
            item for item in candidates
            if all(bool((item.get("details", {}).get(key) or {}).get("pass")) for key in _DIMENSIONS)
        ]
    rows = []
    for item in candidates[: args.limit]:
        details = item.get("details", {})
        rows.append({
            "ts_code": item.get("ts_code"), "name": item.get("name"), "industry": item.get("industry"),
            "score": item.get("score"), "price": item.get("price"), "change_pct": item.get("change_pct"), "RPS": details.get("RPS"),
            "pass": {key: bool((details.get(key) or {}).get("pass")) for key in _DIMENSIONS},
        })
    return {
        "trade_date": meta.get("trade_date"), "min_score": args.min_score,
        "all_dims_pass": args.all_dims_pass,
        "market_ok": meta.get("market_ok"), "market_state": meta.get("market_state"),
        "focus_sectors": meta.get("top_sectors", []), "total_high_score": meta.get("total_high_score"),
        "matched_before_limit": len(candidates), "stocks": rows, "source": "postgresql",
    }


def _smallcap(args: SmallcapArgs, context: AgentToolContext) -> dict:
    result = SmallcapScreeningService(context.session).screen(
        trade_date=args.trade_date, include_factors=False, mv_min=args.mv_min, mv_max=args.mv_max,
        price_max=args.price_max, revenue_min=args.revenue_min, max_fetch=args.max_fetch,
    )
    keys = ("ts_code", "name", "industry", "price", "total_mv", "circ_mv", "revenue", "n_income", "cut_profit", "report_period")
    rows = [{key: item.get(key) for key in keys} for item in result.get("stocks", [])[: args.limit]]
    return {"trade_date": result.get("meta", {}).get("trade_date"), "matched": result.get("meta", {}).get("matched"), "filters": result.get("meta", {}).get("limits"), "stocks": rows, "source": "postgresql"}


def _trend(args: TrendArgs, context: AgentToolContext) -> dict:
    result = TrendScreeningService(context.session).analyze(args.ts_code, args.trade_date)
    chart = result.get("chart", {}) or {}
    compact_chart = {key: value for key, value in chart.items() if not isinstance(value, list)}
    if isinstance(chart.get("trend"), dict):
        compact_chart["trend"] = chart["trend"]
    return {"ts_code": result.get("ts_code"), "trade_date": result.get("trade_date"), "error": result.get("error"), "position_sizing": result.get("position_sizing"), "chart": compact_chart, "micro_analysis": result.get("micro_analysis"), "canslim": result.get("canslim"), "source": "postgresql"}


def _industries(args: IndustryArgs, context: AgentToolContext) -> dict:
    result = CanslimScreeningService(context.session).sector_rankings(trade_date=args.trade_date)
    rankings = result.get("rankings", {})
    rows = []
    for name, values in rankings.items():
        values = values or {}
        rows.append({
            "industry": name,
            "d5_pct": round(float(values.get("d5") or 0.0) * 100, 4),
            "d10_pct": round(float(values.get("d10") or 0.0) * 100, 4),
            "d20_pct": round(float(values.get("d20") or 0.0) * 100, 4),
            "avg_pct": round(float(values.get("avg") or 0.0) * 100, 4),
        })
    rows.sort(key=lambda item: item["avg_pct"], reverse=True)
    return {
        "rankings": rows[: args.limit], "ranking_count": len(rows), "unit": "percent",
        "method": "申万一级行业成分股5/10/20日等权涨幅，三窗口简单平均排序", "source": "postgresql",
    }


def _etf(args: EtfArgs, context: AgentToolContext) -> dict:
    result = EtfScreeningService(context.session).overview(trade_date=args.trade_date)
    rows = []
    for card in result.get("stocks", []):
        slopes = card.get("slope", {})
        rows.append({
            "code": card.get("code"), "name": card.get("name"), "attr": card.get("attr"), "industry": card.get("industry"),
            "price": card.get("price"), "change_pct": card.get("change_pct"), "gain_5d": card.get("gain_5d"),
            "gain_10d": card.get("gain_10d"), "gain_20d": card.get("gain_20d"),
            "slopes": {key: _last(value) for key, value in slopes.items()},
        })
    rows.sort(key=lambda item: float(item.get(args.sort_by) or -999999), reverse=True)
    return {"date": result.get("date"), "total": result.get("total"), "sort_by": args.sort_by, "funds": rows[: args.limit], "source": "postgresql"}


def _news(args: NewsArgs, context: AgentToolContext) -> dict:
    if args.scope == "stock":
        if not args.ts_code:
            raise ValueError("scope=stock 时必须提供 ts_code")
        result = news_service.search_stock_news(args.ts_code.upper(), args.stock_name, args.limit)
        rows = [{"title": item.get("title"), "published_at": item.get("publish_time"), "source": item.get("source"), "url": item.get("url"), "summary": _snippet(item.get("content"), 240)} for item in result.get("results", [])]
        return {"scope": "stock", "ts_code": args.ts_code.upper(), "news": rows, "warning": result.get("warning"), "source": "tushare"}
    result = news_service.get_global_news(limit=max(args.limit * 3, args.limit), category=args.category)
    items = result.get("news", [])
    if args.query:
        needle = args.query.lower()
        items = [item for item in items if needle in (str(item.get("title", "")) + str(item.get("content", ""))).lower()]
    rows = [{"title": item.get("title"), "published_at": item.get("time"), "category": item.get("category"), "source": item.get("source"), "url": item.get("url"), "summary": _snippet(item.get("content"), 240)} for item in items[: args.limit]]
    return {"scope": "global", "query": args.query, "news": rows, "warning": result.get("error"), "source": "eastmoney"}


def _backtest_list(args: BacktestListArgs, context: AgentToolContext) -> dict:
    result = BacktestLibraryService(context.session).list_runs(strategy_id=args.strategy_id, status=args.status, limit=args.limit)
    keep = (
        "run_id", "strategy_id", "strategy_name", "version_no", "status", "start_date", "end_date",
        "initial_capital", "progress_pct", "current_date", "error_message", "finished_at",
    )
    items = []
    for item in result.get("items", []):
        row = {key: item.get(key) for key in keep if key in item}
        row["metrics"] = _compact_metrics(item.get("metrics"))
        items.append(row)
    return {"count": result.get("count", len(items)), "items": items, "source": "postgresql"}


def _backtest_result(args: BacktestResultArgs, context: AgentToolContext) -> dict:
    result = BacktestLibraryService(context.session).get_run(args.run_id)
    if "metrics" not in result:
        return result
    metrics = result.get("metrics") or {}
    return {"run_id": result.get("run_id"), "strategy_name": result.get("strategy_name"), "version_no": result.get("version_no"), "status": result.get("status"), "backtest_start": result.get("backtest_start"), "backtest_end": result.get("backtest_end"), "metrics": _compact_metrics(metrics), "open_positions": result.get("open_positions", []), "corporate_actions": result.get("corporate_actions", []), "source": "postgresql"}


def build_research_tools() -> tuple[AgentTool, ...]:
    return (
        AgentTool(name="run_canslim_screen", title="CANSLIM 八维扫描", description="运行项目八维 CANSLIM，返回评分、八维通过情况、行业与 M 状态。", domain="screening", args_model=CanslimArgs, handler=_canslim),
        AgentTool(name="run_smallcap_screen", title="小市值筛选", description="按财务、市值、股价与基础过滤筛选小市值股票，不返回动量因子。", domain="screening", args_model=SmallcapArgs, handler=_smallcap),
        AgentTool(name="analyze_trend_stock", title="个股趋势诊断", description="查询个股趋势、微观结构、仓位评分及相关 CANSLIM 摘要。", domain="screening", args_model=TrendArgs, handler=_trend),
        AgentTool(name="rank_industry_strength", title="行业强弱排名", description="返回申万一级行业5/10/20日等权涨幅及综合强度排名。", domain="industry", args_model=IndustryArgs, handler=_industries),
        AgentTool(name="get_etf_overview", title="ETF/LOF板块概览", description="返回ETF池最新涨跌、5/10/20日涨幅与均线角度摘要。", domain="fund", args_model=EtfArgs, handler=_etf),
        AgentTool(name="search_recent_news", title="近期新闻", description="查询东财近期财经快讯，或查询Tushare近3日个股新闻；结果保留来源和链接。", domain="news", args_model=NewsArgs, handler=_news),
        AgentTool(name="list_backtest_runs", title="回测历史", description="列出已保存的策略回测摘要、状态和绩效。只读 PostgreSQL。", domain="backtest", args_model=BacktestListArgs, handler=_backtest_list),
        AgentTool(name="get_backtest_result", title="单次回测结果", description="按run_id读取回测状态、绩效指标、持仓与公司行动摘要。", domain="backtest", args_model=BacktestResultArgs, handler=_backtest_result),
    )
