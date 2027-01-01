"""Self-built JoinQuant-style daily event loop for user-authored strategies.

MVP execution uses an AST-restricted Python subset in-process: no imports,
while-loops, classes, dunder attribute access or filesystem/network builtins.
Heavy untrusted workloads should later move to an isolated worker process.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

import math
import statistics

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.backtest.metrics import performance_metrics
from app.backtest.script_contracts import ScriptBacktestRequest
from app.data_sources.tushare.client import _normalize_tscode
from app.repositories.industry_reader import SqlIndustryRepository
from app.repositories.market_reader import SqlMarketRepository
from app.repositories.metadata_reader import SqlMetadataRepository


class StrategyExecutionError(ValueError):
    pass


_FORBIDDEN_NODES = (
    ast.Import, ast.ImportFrom, ast.While, ast.With, ast.AsyncWith, ast.AsyncFor,
    ast.AsyncFunctionDef, ast.ClassDef, ast.Global, ast.Nonlocal, ast.Delete,
)
_FORBIDDEN_NAMES = {
    "__import__", "open", "eval", "exec", "compile", "globals", "locals", "vars",
    "getattr", "setattr", "delattr", "input", "breakpoint", "exit", "quit", "memoryview",
}


def validate_strategy_ast(code: str) -> ast.Module:
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        raise StrategyExecutionError(f"策略代码语法错误，第 {exc.lineno} 行: {exc.msg}") from exc
    for node in ast.walk(tree):
        if isinstance(node, _FORBIDDEN_NODES):
            raise StrategyExecutionError(f"当前回测沙箱暂不支持语法: {type(node).__name__}")
        if isinstance(node, ast.Name) and (node.id in _FORBIDDEN_NAMES or node.id.startswith("__")):
            raise StrategyExecutionError(f"策略不能访问受限名称: {node.id}")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise StrategyExecutionError(f"策略不能访问双下划线属性: {node.attr}")
    return tree


@dataclass
class Position:
    amount: float
    cost_basis: float
    last_price: float


@dataclass
class Portfolio:
    cash: float
    positions: dict[str, Position] = field(default_factory=dict)

    @property
    def available_cash(self) -> float:
        return self.cash

    @property
    def total_value(self) -> float:
        return self.cash + sum(position.amount * position.last_price for position in self.positions.values())


class StrategyContext:
    def __init__(self, portfolio: Portfolio):
        self.portfolio = portfolio
        self.current_dt: date | None = None


class GlobalState:
    pass


class StrategyLogger:
    def __init__(self, messages: list[str]):
        self.messages = messages

    def _write(self, level: str, *args: Any) -> None:
        self.messages.append(f"[{level}] " + " ".join(str(item) for item in args))

    def info(self, *args: Any) -> None:
        self._write("INFO", *args)

    def warn(self, *args: Any) -> None:
        self._write("WARN", *args)

    warning = warn


class ScriptDataPortal:
    def __init__(self, market: SqlMarketRepository, all_dates: list[date], end_date: date):
        self.market = market
        self.all_dates = all_dates
        self.end_date = end_date
        self.date_index = {day: index for index, day in enumerate(all_dates)}
        self._bars: dict[str, dict[date, dict[str, float]]] = {}

    def _load(self, security: str) -> dict[date, dict[str, float]]:
        code = _normalize_tscode(security).upper()
        if code not in self._bars:
            rows = self.market.get_adjusted_ohlc_for_codes([code], self.all_dates[0], self.end_date)
            self._bars[code] = {
                day: {"open": float(op), "high": float(hi), "low": float(lo), "close": float(cl), "volume": float(vol or 0)}
                for _code, day, op, hi, lo, cl, vol in rows
            }
        return self._bars[code]

    def price(self, security: str, day: date, phase: str) -> float | None:
        bar = self._load(security).get(day)
        if not bar:
            return None
        value = bar.get(phase, 0.0)
        return value if value > 0 else None

    def history(self, security: str, current_day: date, phase: str, count: int, fields: tuple[str, ...]) -> pd.DataFrame:
        allowed = {"open", "high", "low", "close", "volume"}
        invalid = set(fields) - allowed
        if invalid:
            raise StrategyExecutionError(f"attribute_history 不支持的字段: {sorted(invalid)}")
        index = self.date_index[current_day]
        end_index = index if phase == "close" else index - 1
        if end_index < 0:
            return pd.DataFrame(columns=list(fields))
        start_index = max(0, end_index - count + 1)
        bars = self._load(security)
        records, labels = [], []
        for day in self.all_dates[start_index:end_index + 1]:
            bar = bars.get(day)
            if bar:
                records.append([bar[name] for name in fields])
                labels.append(day.isoformat())
        return pd.DataFrame(records, index=labels, columns=list(fields))


class StrategyRuntime:
    def __init__(self, session: Session, request: ScriptBacktestRequest):
        self.request = request
        self.market = SqlMarketRepository(session)
        self.metadata = SqlMetadataRepository(session)
        self.industry = SqlIndustryRepository(session)
        self.history_start = request.start_date - timedelta(days=730)
        self.all_dates = sorted(self.market.existing_trade_dates("daily_price", self.history_start, request.end_date))
        self.portal = ScriptDataPortal(self.market, self.all_dates, request.end_date)
        self.portfolio = Portfolio(request.initial_capital)
        self.context = StrategyContext(self.portfolio)
        self.g = GlobalState()
        self.logs: list[str] = []
        self.logger = StrategyLogger(self.logs)
        self.current_day: date | None = None
        self.phase = "open"
        self.benchmark_code = request.benchmark_code
        self.buy_rate = (request.commission_bps + request.slippage_bps) / 10_000.0
        self.sell_rate = (request.commission_bps + request.stamp_duty_sell_bps + request.slippage_bps) / 10_000.0
        self.trades: list[dict[str, Any]] = []
        self.daily_callbacks: list[tuple[Callable, str]] = []
        self.weekly_callbacks: list[tuple[Callable, int, str]] = []
        self._industry_cache: dict[date, dict[str, str]] = {}
        self._code_industry_cache: dict[date, dict[str, str]] = {}

    def _industry_map(self, day: date) -> dict[str, str]:
        if day not in self._code_industry_cache:
            mapping = self.industry.industry_map_as_of(day)
            self._code_industry_cache[day] = mapping
            by_name: dict[str, str] = {}
            for l1 in self.industry.list_classifications():
                by_name[l1.index_code] = l1.industry_name
            self._industry_cache[day] = by_name
        return self._code_industry_cache[day]

    def _log_print(self, *args: Any) -> None:
        self.logger.info(*args)

    def _run_daily(self, func: Callable, time: str = "open") -> None:
        if time not in {"open", "close"}:
            raise StrategyExecutionError("当前日频引擎仅支持 time='open' 或 'close'")
        self.daily_callbacks.append((func, time))

    def _run_weekly(self, func: Callable, weekday: int = 1, time: str = "open") -> None:
        if weekday not in range(1, 6):
            raise StrategyExecutionError("run_weekly weekday 使用 1=周一 … 5=周五")
        if time not in {"open", "close"}:
            raise StrategyExecutionError("当前日频引擎仅支持 time='open' 或 'close'")
        self.weekly_callbacks.append((func, weekday, time))

    def _set_benchmark(self, security: str) -> None:
        self.benchmark_code = _normalize_tscode(security).upper()

    def _attribute_history(self, security: str, count: int, fields: tuple[str, ...] | list[str] = ("close",), **_kwargs: Any) -> pd.DataFrame:
        if self.current_day is None:
            raise StrategyExecutionError("attribute_history 只能在策略回调运行期间调用")
        return self.portal.history(_normalize_tscode(security), self.current_day, self.phase, int(count), tuple(fields))

    def _get_industry_name(self, security: str) -> str:
        if self.current_day is None:
            raise StrategyExecutionError("get_industry_name 只能在策略回调运行期间调用")
        return self._industry_map(self.current_day).get(_normalize_tscode(security).upper(), "")

    def _get_industry_stocks(self, industry: str) -> list[str]:
        if self.current_day is None:
            raise StrategyExecutionError("get_industry_stocks 只能在策略回调运行期间调用")
        code_to_name = self._industry_map(self.current_day)
        target_name = self._industry_cache[self.current_day].get(industry, industry)
        return sorted(code for code, name in code_to_name.items() if name == target_name)

    def _get_all_securities(self) -> list[str]:
        day = self.current_day or self.request.start_date
        rows = self.metadata.list_instruments(asset_type="stock")
        return sorted(
            item.ts_code for item in rows
            if item.list_date is None or item.list_date <= day
            if item.delist_date is None or item.delist_date >= day
        )

    def _mark_positions(self, price_field: str) -> None:
        if self.current_day is None:
            return
        for code, position in self.portfolio.positions.items():
            price = self.portal.price(code, self.current_day, price_field)
            if price is not None:
                position.last_price = price

    def _order_value(self, security: str, value: float, reason: str = "strategy_order") -> dict[str, Any] | None:
        if self.current_day is None:
            raise StrategyExecutionError("下单函数只能在策略回调运行期间调用")
        code = _normalize_tscode(security).upper()
        price = self.portal.price(code, self.current_day, self.phase)
        if price is None:
            return None
        position = self.portfolio.positions.get(code)
        current_value = (position.amount * price) if position else 0.0
        if value > 0:
            gross = min(float(value), self.portfolio.cash / (1.0 + self.buy_rate))
            if gross <= 1e-8:
                return None
            cost = gross * self.buy_rate
            units = gross / price
            self.portfolio.cash -= gross + cost
            if position:
                total_amount = position.amount + units
                position.cost_basis = (position.cost_basis * position.amount + price * units) / total_amount
                position.amount = total_amount
                position.last_price = price
            else:
                position = Position(units, price, price)
                self.portfolio.positions[code] = position
            side = "BUY"
        elif value < 0:
            gross = min(-float(value), current_value)
            if position is None or gross <= 1e-8:
                return None
            units = gross / price
            cost = gross * self.sell_rate
            self.portfolio.cash += gross - cost
            position.amount -= units
            position.last_price = price
            if position.amount <= 1e-10:
                self.portfolio.positions.pop(code, None)
            side = "SELL"
        else:
            return None
        self.trades.append({
            "date": self.current_day.isoformat(), "ts_code": code, "side": side, "price": round(price, 6),
            "quantity": round(units, 6), "amount": round(gross, 2), "cost": round(cost, 2), "reason": reason,
        })
        return {"code": code, "side": side, "price": price, "units": units, "amount": gross, "cost": cost}

    def _order_target_value(self, security: str, target_value: float, reason: str = "strategy_order") -> dict[str, Any] | None:
        if self.current_day is None:
            raise StrategyExecutionError("下单函数只能在策略回调运行期间调用")
        code = _normalize_tscode(security).upper()
        price = self.portal.price(code, self.current_day, self.phase)
        if price is None:
            return None
        position = self.portfolio.positions.get(code)
        current = (position.amount * price) if position else 0.0
        return self._order_value(code, float(target_value) - current, reason)

    def _order_target(self, security: str, amount: float, reason: str = "strategy_order") -> dict[str, Any] | None:
        if self.current_day is None:
            raise StrategyExecutionError("下单函数只能在策略回调运行期间调用")
        code = _normalize_tscode(security).upper()
        price = self.portal.price(code, self.current_day, self.phase)
        if price is None:
            return None
        position = self.portfolio.positions.get(code)
        current_units = position.amount if position else 0.0
        return self._order_value(code, (float(amount) - current_units) * price, reason)

    def _order(self, security: str, amount: float) -> dict[str, Any] | None:
        if self.current_day is None:
            raise StrategyExecutionError("下单函数只能在策略回调运行期间调用")
        price = self.portal.price(_normalize_tscode(security), self.current_day, self.phase)
        return None if price is None else self._order_value(security, float(amount) * price)

    def _order_value_api(self, security: str, value: float) -> dict[str, Any] | None:
        return self._order_value(security, value)

    def _namespace(self, tree: ast.Module) -> dict[str, Any]:
        safe_builtins = {
            "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict, "enumerate": enumerate,
            "float": float, "int": int, "len": len, "list": list, "max": max, "min": min, "print": self._log_print,
            "range": range, "round": round, "set": set, "sorted": sorted, "str": str, "sum": sum, "tuple": tuple, "zip": zip,
            "Exception": Exception, "ValueError": ValueError, "TypeError": TypeError, "KeyError": KeyError,
        }
        namespace: dict[str, Any] = {
            "__builtins__": safe_builtins, "math": math, "statistics": statistics, "np": np, "pd": pd,
            "g": self.g, "log": self.logger,
            "run_daily": self._run_daily, "run_weekly": self._run_weekly, "set_benchmark": self._set_benchmark,
            "attribute_history": self._attribute_history, "get_industry_name": self._get_industry_name,
            "get_industry_stocks": self._get_industry_stocks, "get_all_securities": self._get_all_securities,
            "order": self._order, "order_value": self._order_value_api, "order_target": self._order_target,
            "order_target_value": self._order_target_value,
        }
        exec(compile(tree, "<dovish_strategy>", "exec"), namespace, namespace)
        if not callable(namespace.get("initialize")):
            raise StrategyExecutionError("策略必须定义 initialize(context)")
        return namespace

    def run(self) -> dict[str, Any]:
        tree = validate_strategy_ast(self.request.code)
        namespace = self._namespace(tree)
        self.context.current_dt = self.request.start_date
        try:
            namespace["initialize"](self.context)
        except Exception as exc:
            raise StrategyExecutionError(f"initialize 执行失败: {type(exc).__name__}: {exc}") from exc
        trade_days = [day for day in self.all_dates if self.request.start_date <= day <= self.request.end_date]
        if not trade_days:
            raise StrategyExecutionError("回测区间内没有交易数据")
        benchmark_rows = self.market.get_index_daily(self.benchmark_code, self.request.start_date, self.request.end_date)
        benchmark_prices = {row.trade_date: float(row.close_points) for row in benchmark_rows if row.close_points is not None}
        benchmark_base = next((benchmark_prices[day] for day in trade_days if day in benchmark_prices), None)
        benchmark_last = benchmark_base
        equity_curve = []
        before_start = namespace.get("before_trading_start") if callable(namespace.get("before_trading_start")) else None
        after_end = namespace.get("after_trading_end") if callable(namespace.get("after_trading_end")) else None
        handle_data = namespace.get("handle_data") if callable(namespace.get("handle_data")) else None

        for day in trade_days:
            self.current_day = day
            self.context.current_dt = day
            try:
                if before_start:
                    self.phase = "open"
                    before_start(self.context)
                self.phase = "open"
                self._mark_positions("open")
                for func, callback_time in self.daily_callbacks:
                    if callback_time == "open":
                        func(self.context)
                for func, weekday, callback_time in self.weekly_callbacks:
                    if callback_time == "open" and day.isoweekday() == weekday:
                        func(self.context)
                if handle_data:
                    handle_data(self.context, None)

                self.phase = "close"
                self._mark_positions("close")
                for func, callback_time in self.daily_callbacks:
                    if callback_time == "close":
                        func(self.context)
                for func, weekday, callback_time in self.weekly_callbacks:
                    if callback_time == "close" and day.isoweekday() == weekday:
                        func(self.context)
                if after_end:
                    after_end(self.context)
                self._mark_positions("close")
            except Exception as exc:
                raise StrategyExecutionError(f"策略在 {day.isoformat()} 执行失败: {type(exc).__name__}: {exc}") from exc
            if day in benchmark_prices:
                benchmark_last = benchmark_prices[day]
            benchmark_equity = self.request.initial_capital * benchmark_last / benchmark_base if benchmark_base and benchmark_last else None
            equity_curve.append({
                "date": day.isoformat(), "equity": round(self.portfolio.total_value, 2), "cash": round(self.portfolio.cash, 2),
                "holdings_value": round(self.portfolio.total_value - self.portfolio.cash, 2),
                "benchmark_equity": round(benchmark_equity, 2) if benchmark_equity is not None else None,
            })

        dates = [date.fromisoformat(item["date"]) for item in equity_curve]
        metrics = performance_metrics([item["equity"] for item in equity_curve], dates, risk_free_rate=self.request.risk_free_rate)
        benchmark_values = [item["benchmark_equity"] for item in equity_curve if item["benchmark_equity"] is not None]
        benchmark_dates = [day for day, item in zip(dates, equity_curve) if item["benchmark_equity"] is not None]
        benchmark_metrics = performance_metrics(benchmark_values, benchmark_dates, risk_free_rate=self.request.risk_free_rate) if len(benchmark_values) >= 2 else None
        metrics.update({
            "trade_count": len(self.trades),
            "benchmark": benchmark_metrics,
            "excess_cumulative_return_pct": round(metrics["cumulative_return_pct"] - benchmark_metrics["cumulative_return_pct"], 4) if metrics["cumulative_return_pct"] is not None and benchmark_metrics and benchmark_metrics["cumulative_return_pct"] is not None else None,
        })
        return {
            "status": "ok", "strategy": "custom_script", "request": self.request.model_dump(mode="json", exclude={"code"}),
            "backtest_start": trade_days[0].isoformat(), "backtest_end": trade_days[-1].isoformat(),
            "metrics": metrics, "equity_curve": equity_curve,
            "trades": self.trades, "rebalances": [], "logs": self.logs[-200:],
            "open_positions": [
                {"ts_code": code, "name": code, "industry": self._code_industry_cache.get(trade_days[-1], {}).get(code, ""), "units": round(position.amount, 6), "last_mark": round(position.last_price, 6)}
                for code, position in self.portfolio.positions.items()
            ],
            "assumptions": [
                "日频简化事件驱动：run_daily/run_weekly 仅支持 open/close 两个时点",
                "当前沙箱为AST受限进程内执行：禁止 import、while、class、文件/网络/动态执行；后续可迁移隔离worker",
                "复权价格单位分数份额；order_value/order_target_value 在回调时点按复权开盘价或收盘价立即成交",
                "佣金、卖出印花税、滑点按bps计入；暂不模拟整手、涨跌停、部分成交与成交量冲击",
            ],
        }
