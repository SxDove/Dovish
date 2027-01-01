"""Self-built JoinQuant-style daily event loop for user-authored strategies.

This is an original implementation informed by the public behaviour of
JoinQuant and the local joinquant_pilot reference.  It deliberately keeps the
first version deterministic and auditable:

* daily bars only (no minute/tick fantasy);
* unadjusted cash prices for execution and adjusted series for research;
* T+1, 100-share buy lots, volume participation, commission/tax and slippage;
* a restricted in-process Python subset.  It is not a hostile-code sandbox.

Heavy untrusted workloads must eventually move to an isolated worker process.
"""
from __future__ import annotations

import ast
import builtins as _builtins
import datetime as datetime_module
import math
import re
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, time as dt_time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Callable

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.backtest.metrics import performance_metrics
from app.backtest.script_contracts import ScriptBacktestRequest
from app.data_sources.tushare.client import _normalize_tscode
from app.repositories.industry_reader import SqlIndustryRepository
from app.repositories.market_reader import SqlMarketRepository
from app.repositories.metadata_reader import SqlMetadataRepository
from app.services.screening.smallcap import SmallcapScreeningService
from app.services.screening.canslim import CanslimScreeningService


class StrategyExecutionError(ValueError):
    """A strategy syntax, API-usage or runtime error safe to show to its author."""


_SUFFIX_MAP = {
    ".XSHG": ".SH",
    ".XSHE": ".SZ",
    ".XBSE": ".BJ",
    ".BJSE": ".BJ",
    ".SS": ".SH",
    ".SZSE": ".SZ",
}


def normalize_security(security: Any) -> str:
    """Normalize Tushare, JoinQuant and bare A-share codes to Dovish codes."""
    code = str(security).strip().upper()
    if code.startswith("SH") and code[2:].isdigit():
        code = f"{code[2:]}.SH"
    elif code.startswith("SZ") and code[2:].isdigit():
        code = f"{code[2:]}.SZ"
    elif code.startswith("BJ") and code[2:].isdigit():
        code = f"{code[2:]}.BJ"
    symbol, separator, suffix = code.rpartition(".")
    if separator:
        code = f"{symbol}.{_SUFFIX_MAP.get('.' + suffix, '.' + suffix).lstrip('.')}"
    return _normalize_tscode(code).upper()


_FORBIDDEN_NODES = (
    ast.While, ast.With, ast.AsyncWith, ast.AsyncFor, ast.AsyncFunctionDef,
    ast.ClassDef, ast.Global, ast.Nonlocal, ast.Delete,
)
_FORBIDDEN_NAMES = {
    "__import__", "open", "eval", "exec", "compile", "globals", "locals", "vars",
    "getattr", "setattr", "delattr", "input", "breakpoint", "exit", "quit", "memoryview",
}
_ALLOWED_IMPORTS = {
    ("numpy", None, "np"),
    ("pandas", None, "pd"),
    ("math", None, None),
    ("statistics", None, None),
    ("datetime", None, None),
}


def _runtime_import(name: str, globals: Any = None, locals: Any = None, fromlist: tuple = (), level: int = 0):
    """Allow Python's own helpers to import runtime dependencies lazily.

    User source still cannot spell an import other than the whitelisted no-op
    compatibility headers because AST validation rejects Import/ImportFrom and
    the name __import__.  CPython internals (for example strftime) may still
    ask the builtins mapping for their standard-library helpers.
    """
    allowed_roots = {
        "time", "_strptime", "locale", "datetime", "calendar", "math", "statistics",
        "numpy", "pandas", "re", "enum", "functools", "itertools", "collections",
        "contextlib", "threading",
    }
    if str(name).split(".", 1)[0] not in allowed_roots:
        raise ImportError(f"策略运行时禁止加载模块: {name}")
    return _builtins.__import__(name, globals, locals, fromlist, level)


def _allowed_import(stmt: ast.stmt) -> bool:
    if isinstance(stmt, ast.ImportFrom) and stmt.level == 0 and stmt.module == "jqdata":
        return True
    if isinstance(stmt, ast.ImportFrom) and stmt.level == 0 and stmt.module == "datetime":
        return all(alias.name in {"date", "timedelta"} and alias.asname is None for alias in stmt.names)
    if isinstance(stmt, ast.Import) and len(stmt.names) == 1:
        item = stmt.names[0]
        return (item.name, None, item.asname) in _ALLOWED_IMPORTS
    return False


def validate_strategy_ast(code: str) -> ast.Module:
    """Parse strategy code and allow a tiny, no-op import compatibility header.

    Accepted top-level imports are removed before execution and served from
    the already curated namespace: from jqdata import *, import numpy as np,
    import pandas as pd, import math/statistics/datetime, and
    from datetime import date/timedelta.  Every other import remains blocked.
    """
    source = code.lstrip("\ufeff")
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        raise StrategyExecutionError(f"策略代码语法错误，第 {exc.lineno} 行: {exc.msg}") from exc
    allowed_ids: set[int] = set()
    for statement in tree.body:
        if _allowed_import(statement):
            allowed_ids.add(id(statement))
    tree.body = [ast.copy_location(ast.Pass(), statement) if id(statement) in allowed_ids else statement for statement in tree.body]
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            raise StrategyExecutionError("当前回测沙箱只允许 jqdata/numpy/pandas/math/statistics/datetime 的兼容导入")
        if isinstance(node, _FORBIDDEN_NODES):
            raise StrategyExecutionError(f"当前回测沙箱暂不支持语法: {type(node).__name__}")
        if isinstance(node, ast.Name) and (node.id in _FORBIDDEN_NAMES or node.id.startswith("__")):
            raise StrategyExecutionError(f"策略不能访问受限名称: {node.id}")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise StrategyExecutionError(f"策略不能访问双下划线属性: {node.attr}")
    return tree


_BASE_TIMES = {
    "open": dt_time(9, 30),
    "close": dt_time(15, 0),
    "before_open": dt_time(9, 0),
    "after_close": dt_time(15, 30),
    "morning": dt_time(8, 0),
    "night": dt_time(20, 0),
    "every_bar": dt_time(9, 30),
}
_OFFSET_TIME = re.compile(r"^(open|close)\s*([+-])\s*((?:\d+[mh])+)$", re.I)


def parse_schedule_time(expr: str | dt_time) -> dt_time:
    """Parse JoinQuant schedule expressions used by run_daily/weekly/monthly."""
    if isinstance(expr, dt_time):
        return expr
    value = str(expr).strip().lower()
    if value in _BASE_TIMES:
        return _BASE_TIMES[value]
    match = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", value)
    if match:
        return dt_time(int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))
    match = _OFFSET_TIME.match(value)
    if match:
        base = _BASE_TIMES[match.group(1)]
        seconds = sum(
            int(amount) * (60 if unit.lower() == "m" else 3600)
            for amount, unit in re.findall(r"(\d+)([mh])", match.group(3), flags=re.I)
        )
        anchor = datetime.combine(date(2000, 1, 1), base) + timedelta(seconds=(1 if match.group(2) == "+" else -1) * seconds)
        return anchor.time()
    raise StrategyExecutionError(
        f"无法解析调度时间 {expr!r}；可用 open/close/before_open/after_close、HH:MM 或 open-30m 形式"
    )


def phase_for_time(at: dt_time) -> str:
    """Map an event clock to the daily-bar phase whose prices it may observe."""
    if at < dt_time(9, 30):
        return "before_open"
    if at < dt_time(15, 0):
        return "open"
    if at < dt_time(15, 10):
        return "close"
    return "after_close"


def nth_period_dates(days: list[date], period: str, nth: int) -> set[date]:
    """JoinQuant ordinal semantics with negative-from-end and edge clamping."""
    buckets: dict[Any, list[date]] = {}
    for day in days:
        if period == "day":
            key: Any = day
        elif period == "week":
            iso = day.isocalendar()
            key = (iso.year, iso.week)
        else:
            key = (day.year, day.month)
        buckets.setdefault(key, []).append(day)
    selected: set[date] = set()
    for group in buckets.values():
        index = min(nth, len(group)) - 1 if nth > 0 else max(len(group) + nth, 0)
        selected.add(group[index])
    return selected


class DateList(list):
    """get_trade_days result: list-compatible with NumPy-like size/shape/toList."""

    def tolist(self) -> list[date]:
        return list(self)

    @property
    def size(self) -> int:
        return len(self)

    @property
    def shape(self) -> tuple[int]:
        return (len(self),)

    @property
    def ndim(self) -> int:
        return 1

    def __getitem__(self, item):
        result = super().__getitem__(item)
        return DateList(result) if isinstance(item, slice) else result


@dataclass
class Position:
    code: str
    amount: int = 0
    closeable_amount: int = 0
    avg_cost: float = 0.0
    last_price: float = 0.0
    today_bought: int = 0
    init_time: datetime | None = None

    @property
    def value(self) -> float:
        return self.amount * self.last_price

    @property
    def total_amount(self) -> int:
        return self.amount

    @property
    def security(self) -> str:
        return self.code

    @property
    def price(self) -> float:
        return self.last_price

    @property
    def sellable_amount(self) -> int:
        return self.closeable_amount

    @property
    def acc_avg_cost(self) -> float:
        return self.avg_cost

    @property
    def cost_basis(self) -> float:
        return self.avg_cost


class _Positions(dict):
    def __missing__(self, code: str) -> Position:
        return Position(code)

    def __iter__(self):
        return iter(list(self.keys()))

    def keys(self):
        return list(dict.keys(self))

    def values(self):
        return [dict.__getitem__(self, key) for key in list(dict.keys(self))]

    def items(self):
        return [(key, dict.__getitem__(self, key)) for key in list(dict.keys(self))]


@dataclass
class Portfolio:
    cash: float
    positions: dict[str, Position] = field(default_factory=_Positions)
    starting_cash: float = 0.0
    inout: float = 0.0

    def __post_init__(self):
        if not self.starting_cash:
            self.starting_cash = self.cash

    def deposit(self, amount: float) -> None:
        value = float(amount)
        self.cash += value
        self.inout += value

    @property
    def available_cash(self) -> float:
        return self.cash

    @property
    def inout_cash(self) -> float:
        return self.inout

    @property
    def total_value(self) -> float:
        return self.cash + self.positions_value

    @property
    def positions_value(self) -> float:
        return sum(position.value for position in dict.values(self.positions))

    @property
    def portfolio_value(self) -> float:
        return self.total_value

    @property
    def returns(self) -> float:
        return self.total_value / self.starting_cash - 1.0 if self.starting_cash else 0.0

    @property
    def long_positions(self) -> dict[str, Position]:
        return self.positions

    @property
    def short_positions(self) -> dict:
        return {}

    def new_day(self) -> None:
        for position in dict.values(self.positions):
            position.closeable_amount = position.amount
            position.today_bought = 0


@dataclass
class OrderCost:
    open_tax: float = 0.0
    close_tax: float = 0.001
    open_commission: float = 0.0003
    close_commission: float = 0.0003
    close_today_commission: float = 0.0
    min_commission: float = 5.0
    type: str = "stock"


class Slippage:
    def cost(self, price: float, side: str) -> float:
        raise NotImplementedError


@dataclass
class FixedSlippage(Slippage):
    spread: float = 0.0

    def cost(self, price: float, side: str) -> float:
        return (self.spread / 2.0) * (1.0 if side == "buy" else -1.0)


@dataclass
class PriceRelatedSlippage(Slippage):
    rate: float = 0.00246

    def cost(self, price: float, side: str) -> float:
        return price * (self.rate / 2.0) * (1.0 if side == "buy" else -1.0)


@dataclass
class StepRelatedSlippage(Slippage):
    step: int = 0
    type: str = "futures"

    def cost(self, price: float, side: str) -> float:
        return 0.0


@dataclass
class _BpsSlippage(Slippage):
    rate: float

    def cost(self, price: float, side: str) -> float:
        return price * self.rate * (1.0 if side == "buy" else -1.0)


class MarketOrderStyle:
    def __init__(self, limit_price: float | None = None):
        self.limit_price = limit_price


class LimitOrderStyle:
    def __init__(self, limit_price: float):
        self.limit_price = float(limit_price)


class OrderStatus(str):
    __slots__ = ("_jq_name",)

    def __new__(cls, value: str, jq_name: str):
        obj = str.__new__(cls, value)
        obj._jq_name = jq_name
        return obj

    def __str__(self) -> str:
        return self._jq_name

    def __repr__(self) -> str:
        return f"OrderStatus.{self._jq_name}"

    @property
    def name(self) -> str:
        return self._jq_name

    @property
    def jq_value(self) -> int:
        return {"new": 8, "open": 0, "filled": 1, "canceled": 2, "rejected": 3, "held": 4}[self._jq_name]


OrderStatus.new = OrderStatus("pending", "new")
OrderStatus.open = OrderStatus("pending", "open")
OrderStatus.filled = OrderStatus("filled", "filled")
OrderStatus.held = OrderStatus("filled", "held")
OrderStatus.canceled = OrderStatus("canceled", "canceled")
OrderStatus.rejected = OrderStatus("rejected", "rejected")


@dataclass
class Order:
    id: int
    time: datetime
    code: str
    side: str
    amount: float
    price: float | None = None
    filled: float = 0.0
    status: str = OrderStatus.open
    reason: str = ""
    style: str = "market"
    limit_price: float | None = None

    @property
    def order_id(self) -> int:
        return self.id

    @property
    def is_buy(self) -> bool:
        return self.side == "buy"

    @property
    def security(self) -> str:
        return self.code


@dataclass
class Trade:
    time: datetime
    code: str
    side: str
    price: float
    amount: int
    commission: float = 0.0
    tax: float = 0.0
    order_id: int | None = None
    pnl: float = 0.0
    trade_id: int | None = None

    @property
    def value(self) -> float:
        return self.price * self.amount

    @property
    def security(self) -> str:
        return self.code


@dataclass
class ScheduledTask:
    func: Callable
    period: str
    nth: int
    at: dt_time
    seq: int
    dates: set[date] = field(default_factory=set)


class StrategyContext:
    def __init__(self, portfolio: Portfolio, capital_base: float, benchmark: str):
        self.portfolio = portfolio
        self.subportfolios: list[Portfolio] = [portfolio]
        self.capital_base = capital_base
        self.current_dt: datetime | None = None
        self.previous_date: date | None = None
        self.benchmark = benchmark
        self.universe: list[str] = []
        self.run_params = {
            "type": "simple_backtest", "frequency": "day", "security_base": None,
        }


class GlobalState:
    pass


class StrategyLogger:
    def __init__(self, messages: list[str]):
        self.messages = messages
        self.level = "info"

    def _write(self, level: str, *args: Any) -> None:
        if not args:
            message = ""
        elif len(args) == 1:
            message = str(args[0])
        else:
            try:
                message = str(args[0]) % args[1:] if "%" in str(args[0]) else " ".join(str(item) for item in args)
            except (TypeError, ValueError):
                message = " ".join(str(item) for item in args)
        self.messages.append(f"[{level}] {message}")

    def debug(self, *args: Any) -> None:
        self._write("DEBUG", *args)

    def info(self, *args: Any) -> None:
        self._write("INFO", *args)

    def warn(self, *args: Any) -> None:
        self._write("WARN", *args)

    warning = warn

    def error(self, *args: Any) -> None:
        self._write("ERROR", *args)

    def set_level(self, *_args: Any, **_kwargs: Any) -> None:
        return None


@dataclass
class SecurityInfo:
    code: str
    display_name: str
    name: str
    start_date: date | None
    end_date: date | None
    type: str


class ScriptDataPortal:
    """Read-only daily data adapter with point-in-time visibility controls."""

    PRICE_FIELDS = ("open", "high", "low", "close", "pre_close", "volume", "money")

    def __init__(self, market: SqlMarketRepository, all_dates: list[date], end_date: date):
        self.market = market
        self.all_dates = all_dates
        self.end_date = end_date
        self.date_index = {day: index for index, day in enumerate(all_dates)}
        self._bars: dict[str, dict[date, dict[str, float]]] = {}

    def _load(self, security: str) -> dict[date, dict[str, float]]:
        code = normalize_security(security)
        if code not in self._bars:
            rows = self.market.get_trading_bars_for_codes([code], self.all_dates[0], self.end_date) if self.all_dates else []
            bars: dict[date, dict[str, float]] = {}
            for _code, day, raw_open, raw_high, raw_low, raw_close, raw_prev, raw_volume, raw_amount, raw_factor in rows:
                op, hi, lo, cl = (float(value or 0.0) for value in (raw_open, raw_high, raw_low, raw_close))
                bars[day] = {
                    "open": op, "high": hi, "low": lo, "close": cl,
                    "pre_close": float(raw_prev or 0.0), "volume": float(raw_volume or 0.0),
                    "money": float(raw_amount or 0.0), "factor": float(raw_factor or 1.0),
                }
            self._bars[code] = bars
        return self._bars[code]

    def bar(self, security: str, day: date | None) -> dict[str, float] | None:
        if day is None:
            return None
        return self._load(security).get(day)

    def price(self, security: str, day: date | None, phase: str) -> float | None:
        bar = self.bar(security, day)
        if not bar:
            return None
        if phase == "open":
            value = bar.get("open", 0.0)
        elif phase in {"close", "after_close"}:
            value = bar.get("close", 0.0)
        else:
            value = bar.get("pre_close", 0.0)
        return value if value > 0 else None

    def reference_factor(self, security: str, as_of: date | None) -> float:
        bars = self._load(security)
        if as_of is not None:
            current = bars.get(as_of)
            if current and current.get("factor", 0.0) > 0:
                return current["factor"]
            for day in reversed(self.all_dates):
                if day > as_of:
                    continue
                bar = bars.get(day)
                if bar and bar.get("factor", 0.0) > 0:
                    return bar["factor"]
        return 1.0

    @staticmethod
    def _field_value(bar: dict[str, float], name: str, fq: str | None, reference_factor: float) -> float:
        raw = float(bar.get(name, 0.0))
        if name in {"volume", "money"} or fq in {None, "", "none", "None"}:
            return raw
        factor = float(bar.get("factor", 1.0))
        normalized = str(fq).lower()
        if normalized in {"post", "hfq"}:
            return raw * factor
        if normalized in {"pre", "qfq"}:
            return raw * factor / reference_factor if reference_factor > 0 else raw
        raise StrategyExecutionError(f"不支持复权方式 fq={fq!r}；可用 None/pre/qfq/post/hfq")

    @staticmethod
    def _empty_frame(fields: tuple[str, ...]) -> pd.DataFrame:
        index = pd.DatetimeIndex([], name="date")
        return pd.DataFrame({name: pd.Series(dtype="float64") for name in fields}, index=index)

    def frame(
        self,
        security: str,
        *,
        start_date: date | None,
        end_date: date | None,
        count: int | None,
        fields: tuple[str, ...],
        fq: str | None,
        factor_as_of: date | None = None,
    ) -> pd.DataFrame:
        invalid = set(fields) - set(self.PRICE_FIELDS)
        if invalid:
            raise StrategyExecutionError(f"行情字段不支持: {sorted(invalid)}；可用 {list(self.PRICE_FIELDS)}")
        if count is not None and int(count) <= 0:
            return self._empty_frame(fields)
        bars = self._load(security)
        candidate_days = [
            day for day in self.all_dates
            if day in bars
            and (start_date is None or day >= start_date)
            and (end_date is None or day <= end_date)
        ]
        if count is not None:
            candidate_days = candidate_days[-int(count):]
        if not candidate_days:
            return self._empty_frame(fields)
        reference_factor = self.reference_factor(security, factor_as_of or end_date)
        records = [[self._field_value(bars[day], name, fq, reference_factor) for name in fields] for day in candidate_days]
        index = pd.DatetimeIndex(pd.to_datetime(candidate_days), name="date")
        return pd.DataFrame(records, index=index, columns=list(fields), dtype="float64")


@dataclass
class CurrentDataSnapshot:
    paused: bool
    high_limit: float
    low_limit: float
    last_price: float
    day_open: float
    name: str
    is_st: bool


class CurrentDataView:
    def __init__(self, runtime: "StrategyRuntime", day: date):
        self.runtime = runtime
        self.day = day

    def __getitem__(self, security: str) -> CurrentDataSnapshot:
        return self.runtime._current_snapshot(normalize_security(security), self.day)


class StrategyRuntime:
    HOOK_BEFORE_TRADING = dt_time(9, 20)
    HOOK_HANDLE_DATA = dt_time(9, 30)
    HOOK_AFTER_TRADING = dt_time(15, 10)

    def __init__(
        self, session: Session, request: ScriptBacktestRequest,
        progress_callback: Callable[[int, int, date, float], None] | None = None,
    ):
        self.session = session
        self.request = request
        self.progress_callback = progress_callback
        self.market = SqlMarketRepository(session)
        self.metadata = SqlMetadataRepository(session)
        self.industry = SqlIndustryRepository(session)
        self.history_start = request.start_date - timedelta(days=730)
        self.all_dates = sorted(self.market.existing_trade_dates("daily_price", self.history_start, request.end_date))
        self.trade_days = [day for day in self.all_dates if request.start_date <= day <= request.end_date]
        self.portal = ScriptDataPortal(self.market, self.all_dates, request.end_date)
        self.portfolio = Portfolio(float(request.initial_capital))
        self.benchmark_code = normalize_security(request.benchmark_code)
        self.context = StrategyContext(self.portfolio, float(request.initial_capital), self.benchmark_code)
        self.g = GlobalState()
        self.logs: list[str] = []
        self.logger = StrategyLogger(self.logs)
        self.current_day: date | None = None
        self.current_dt: datetime | None = None
        self.phase = "before_open"
        self.options: dict[str, Any] = {"use_real_price": True}
        self.cost = OrderCost(
            open_tax=0.0,
            close_tax=float(request.stamp_duty_sell_bps) / 10_000.0,
            open_commission=float(request.commission_bps) / 10_000.0,
            close_commission=float(request.commission_bps) / 10_000.0,
            min_commission=float(request.min_commission),
            type="stock",
        )
        self.slippage: Slippage = _BpsSlippage(float(request.slippage_bps) / 10_000.0)
        self.volume_ratio = float(request.volume_ratio)
        self.trades: list[Trade] = []
        self.orders: list[Order] = []
        self.tasks: list[ScheduledTask] = []
        self._task_seq = 0
        self._order_seq = 0
        self._trade_seq = 0
        self.records: list[dict[str, Any]] = []
        self._instruments = {item.ts_code: item for item in self.metadata.list_instruments(asset_type="stock")}
        self._industry_cache: dict[date, dict[str, str]] = {}
        self._code_industry_cache: dict[date, dict[str, str]] = {}
        self._smallcap_cache: dict[tuple[Any, ...], pd.DataFrame] = {}
        self._adjusted_return_cache: dict[tuple[date, int, date], dict[str, float]] = {}
        self._canslim_cache: dict[tuple[date, int], dict[str, Any]] = {}
        self.corporate_actions: list[dict[str, Any]] = []
        loader = getattr(self.industry, "list_memberships", None)
        self._industry_memberships = list(loader()) if callable(loader) else None
        self._memberships_by_code: dict[str, list[Any]] = {}
        if self._industry_memberships is not None:
            for row in self._industry_memberships:
                self._memberships_by_code.setdefault(str(row.ts_code).upper(), []).append(row)
        self._classification_by_code = {item.index_code: item.industry_name for item in self.industry.list_classifications()}
        self._classification_code_by_name = {name: code for code, name in self._classification_by_code.items()}

    # ------------------------------------------------------------------ metadata
    def _industry_map(self, day: date) -> dict[str, str]:
        if day not in self._code_industry_cache:
            if self._industry_memberships is None:
                mapping = self.industry.industry_map_as_of(day)
            else:
                mapping = {
                    str(row.ts_code).upper(): row.l1_name
                    for row in self._industry_memberships
                    if row.in_date <= day and (row.out_date is None or row.out_date > day)
                }
            self._code_industry_cache[day] = mapping
            self._industry_cache[day] = dict(self._classification_by_code)
        return self._code_industry_cache[day]

    def _industry_name_for(self, day: date, code: str) -> str:
        normalized = normalize_security(code)
        if self._industry_memberships is None:
            return self._industry_map(day).get(normalized, "")
        for row in self._memberships_by_code.get(normalized, []):
            if row.in_date <= day and (row.out_date is None or row.out_date > day):
                return str(row.l1_name)
        return ""

    def _log_print(self, *args: Any) -> None:
        self.logger.info(*args)

    # ------------------------------------------------------------------ config APIs
    def _set_option(self, key: str, value: Any) -> None:
        if key == "order_volume_ratio":
            ratio = float(value)
            if ratio <= 0 or ratio > 1:
                raise StrategyExecutionError("order_volume_ratio 必须在 (0, 1] 范围内")
            self.volume_ratio = ratio
        self.options[str(key)] = value

    def _set_order_cost(self, cost: Any, type: str = "stock", ref: Any = None) -> None:  # noqa: A002
        required = ("open_tax", "close_tax", "open_commission", "close_commission", "min_commission")
        if any(not hasattr(cost, name) for name in required):
            raise StrategyExecutionError("set_order_cost 需要 OrderCost 对象")
        try:
            cost.type = type
        except AttributeError:
            pass
        self.cost = cost

    def _set_slippage(self, object: Any = None, type: str = "stock", ref: Any = None, slippage: Any = None) -> None:  # noqa: A002
        target = object if object is not None else slippage
        if target is None or not callable(getattr(target, "cost", None)):
            raise StrategyExecutionError("set_slippage 需要 FixedSlippage/PriceRelatedSlippage 等对象")
        self.slippage = target

    def _set_benchmark(self, security: str) -> None:
        self.benchmark_code = normalize_security(security)
        self.context.benchmark = self.benchmark_code

    def _set_universe(self, security_list: Any) -> None:
        self.context.universe = [normalize_security(item) for item in security_list]

    def _inout_cash(self, cash: float, pindex: int = 0) -> None:
        if int(pindex) != 0:
            raise StrategyExecutionError("当前仅支持单账户 pindex=0")
        self.portfolio.deposit(float(cash))

    def _disable_cache(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def _send_message(self, message: Any, channel: Any = None, **_kwargs: Any) -> None:
        self.logger.info(f"[send_message:{channel or 'default'}] {message}")

    def enable_profile(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    # ------------------------------------------------------------------ scheduler
    def _register(self, func: Callable, period: str, nth: int, time_expr: str | dt_time) -> ScheduledTask:
        if not callable(func):
            raise StrategyExecutionError("run_daily/run_weekly/run_monthly 需要可调用函数")
        if period != "day" and int(nth) == 0:
            raise StrategyExecutionError(f"run_{period} 的序数不能为 0")
        task = ScheduledTask(
            func=func, period=period, nth=int(nth), at=parse_schedule_time(time_expr),
            seq=self._task_seq,
        )
        self._task_seq += 1
        task.dates = set(self.trade_days) if period == "day" else nth_period_dates(self.trade_days, period, int(nth))
        self.tasks.append(task)
        return task

    def _run_daily(self, func: Callable, time: str | dt_time = "open", reference_security: str | None = None) -> ScheduledTask:
        return self._register(func, "day", 1, time)

    def _run_weekly(self, func: Callable, weekday: int = 1, time: str | dt_time = "open", reference_security: str | None = None, force: bool = False) -> ScheduledTask:
        return self._register(func, "week", int(weekday), time)

    def _run_monthly(self, func: Callable, monthday: int = 1, time: str | dt_time = "open", reference_security: str | None = None, force: bool = False) -> ScheduledTask:
        return self._register(func, "month", int(monthday), time)

    def _unschedule_all(self) -> None:
        self.tasks.clear()

    # ------------------------------------------------------------------ data APIs
    @staticmethod
    def _fields(value: Any, default: tuple[str, ...]) -> tuple[str, ...]:
        if value is None:
            return default
        if isinstance(value, str):
            return (value,)
        return tuple(str(item) for item in value)

    def _visible_end(self) -> date | None:
        if self.current_day is None:
            return max((day for day in self.all_dates if day < self.request.start_date), default=None)
        if self.phase in {"before_open", "open"}:
            index = self.portal.date_index.get(self.current_day, 0)
            return self.all_dates[index - 1] if index > 0 else None
        return self.current_day

    def _attribute_history(
        self, security: str, count: int, *args: Any, unit: str = "1d",
        fields: Any = None, skip_paused: bool = True, df: bool = True, fq: str | None = "pre",
    ) -> pd.DataFrame | dict[str, np.ndarray]:
        if self.current_day is None:
            raise StrategyExecutionError("attribute_history 只能在策略回调或 initialize 中调用")
        positional = list(args)
        if positional and isinstance(positional[0], str) and positional[0].lower() in {"1d", "daily", "day"}:
            unit = positional.pop(0)
        if positional:
            fields = positional.pop(0)
        if positional:
            skip_paused = bool(positional.pop(0))
        if positional:
            df = bool(positional.pop(0))
        if positional:
            fq = positional.pop(0)
        if positional:
            raise StrategyExecutionError("attribute_history 位置参数过多")
        if str(unit).lower() not in {"1d", "daily", "day"}:
            raise StrategyExecutionError("当前日频引擎只支持 attribute_history(unit='1d')")
        wanted = self._fields(fields, self.portal.PRICE_FIELDS)
        index = self.portal.date_index.get(self.current_day)
        previous_day = self.all_dates[index - 1] if index is not None and index > 0 else None
        if index == 0:
            frame = self.portal._empty_frame(wanted)
        else:
            frame = self.portal.frame(
                normalize_security(security), start_date=None, end_date=previous_day, count=int(count),
                fields=wanted, fq=fq, factor_as_of=self.current_day,
            )
        return frame if df else {name: frame[name].to_numpy() for name in wanted}

    def _get_price(
        self, security: str | list[str], start_date: Any = None, end_date: Any = None,
        frequency: str = "daily", fields: Any = None, skip_paused: bool = False,
        fq: str | None = "pre", count: int | None = None, panel: bool = False,
        fill_paused: bool = True, **_kwargs: Any,
    ) -> pd.DataFrame:
        if frequency not in {"daily", "1d", "day"}:
            raise StrategyExecutionError("当前只提供日频 get_price；分钟/tick 数据未接入")
        if panel:
            raise StrategyExecutionError("panel=True 已废弃，请使用 panel=False")
        multi = not isinstance(security, str)
        codes = [normalize_security(item) for item in security] if multi else [normalize_security(security)]
        wanted = self._fields(fields, self.portal.PRICE_FIELDS)
        visible_end = self._visible_end()
        requested_end = self._as_date(end_date)
        end = min(visible_end, requested_end) if visible_end and requested_end else (visible_end or requested_end)
        start = self._as_date(start_date)
        if end is None and start is not None:
            end = visible_end
        frames: list[tuple[str, pd.DataFrame]] = []
        for code in codes:
            frame = self.portal.frame(
                code, start_date=start, end_date=end, count=int(count) if count is not None else None,
                fields=wanted, fq=fq, factor_as_of=end,
            )
            if not frame.empty:
                frames.append((code, frame))
        if not multi:
            return frames[0][1] if frames else self.portal._empty_frame(wanted)
        if not frames:
            index = pd.DatetimeIndex([], name="date")
            return pd.DataFrame({"time": pd.Series(dtype="datetime64[ns]"), "code": pd.Series(dtype="object"), **{name: pd.Series(dtype="float64") for name in wanted}}, index=index)
        parts = []
        for code, frame in frames:
            item = frame.copy()
            item.insert(0, "time", item.index)
            item.insert(1, "code", code)
            parts.append(item)
        return pd.concat(parts).sort_index()

    def _history(
        self, count: int, unit: str = "1d", field: str = "close",
        security_list: Any = None, df: bool = True, skip_paused: bool = False,
        fq: str | None = "pre",
    ) -> pd.DataFrame | dict[str, np.ndarray]:
        if self.current_day is None:
            raise StrategyExecutionError("history 只能在策略回调或 initialize 中调用")
        if str(unit).lower() not in {"1d", "daily", "day"}:
            raise StrategyExecutionError("当前日频引擎只支持 history(unit='1d')")
        pool = security_list if security_list is not None else self.context.universe
        if pool is None:
            raise StrategyExecutionError("history 需要 security_list，或先在 initialize 中调用 set_universe")
        codes = [normalize_security(item) for item in ([pool] if isinstance(pool, str) else pool)]
        if not codes:
            return pd.DataFrame()
        index = self.portal.date_index.get(self.current_day, 0)
        previous_day = self.all_dates[index - 1] if index > 0 else None
        columns: dict[str, pd.Series] = {}
        for code in codes:
            if index == 0:
                columns[code] = pd.Series(dtype="float64", index=pd.DatetimeIndex([], name="date"))
                continue
            frame = self.portal.frame(
                code, start_date=None, end_date=previous_day, count=int(count),
                fields=(field,), fq=fq, factor_as_of=self.current_day,
            )
            columns[code] = frame[field].tail(int(count))
        wide = pd.DataFrame(columns).sort_index()
        if df:
            return wide
        return {code: wide[code].to_numpy() if code in wide else np.array([]) for code in codes}

    @staticmethod
    def _as_date(value: Any) -> date | None:
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return pd.Timestamp(value).date()

    def _get_trade_days(self, start_date: Any = None, end_date: Any = None, count: int | None = None) -> DateList:
        start, end = self._as_date(start_date), self._as_date(end_date)
        days = [day for day in self.all_dates if (start is None or day >= start) and (end is None or day <= end)]
        if count is not None and int(count) > 0:
            days = days[-int(count):]
        return DateList(days)

    def _get_all_trade_days(self) -> DateList:
        return DateList(self.all_dates)

    def _get_all_securities(self, types: Any = None, date: Any = None) -> list[str]:
        day = self._as_date(date) or self.current_day or self.request.start_date
        if self.current_day is not None and day > self.current_day:
            raise StrategyExecutionError(f"禁止读取未来证券状态: {day.isoformat()} 晚于当前交易日 {self.current_day.isoformat()}")
        return sorted(
            item.ts_code for item in self._instruments.values()
            if (item.list_date is None or item.list_date <= day)
            and (item.delist_date is None or item.delist_date >= day)
        )

    def _get_security_info(self, security: str) -> SecurityInfo | None:
        code = normalize_security(security)
        item = self._instruments.get(code)
        if item is None:
            return None
        return SecurityInfo(code=code, display_name=item.name, name=item.name, start_date=item.list_date, end_date=item.delist_date, type="stock")

    def _record(self, **kwargs: Any) -> None:
        when = self.current_dt or datetime.combine(self.request.start_date, dt_time(9, 0))
        self.records.append({"date": when.isoformat(), **kwargs})

    def _get_smallcap_candidates(
        self, trade_date: Any = None, *, mv_min: float = 10.0, mv_max: float = 100.0,
        price_max: float = 10.0, revenue_min: float = 1.0, exclude_st: bool = True,
        min_list_days: int = 365, max_fetch: int = 600,
    ) -> pd.DataFrame:
        """Return point-in-time small-cap filters without either momentum factor."""
        if self.current_day is None:
            raise StrategyExecutionError("get_smallcap_candidates 只能在策略运行期间调用")
        visible = self._visible_end()
        requested = self._as_date(trade_date)
        signal_day = requested or visible
        if signal_day is None or visible is None:
            return pd.DataFrame()
        if requested is not None and requested > visible:
            raise StrategyExecutionError(f"禁止读取未来小市值快照: {requested.isoformat()} 晚于可见交易日 {visible.isoformat()}")
        cache_key = (
            signal_day, float(mv_min), float(mv_max), float(price_max), float(revenue_min),
            bool(exclude_st), int(min_list_days), int(max_fetch),
        )
        if cache_key not in self._smallcap_cache:
            snapshot = SmallcapScreeningService(self.session).screen(
                trade_date=signal_day, include_factors=False, mv_min=float(mv_min), mv_max=float(mv_max),
                price_max=float(price_max), revenue_min=float(revenue_min), exclude_st=bool(exclude_st),
                min_list_days=int(min_list_days), max_fetch=int(max_fetch),
                instruments={code: item for code, item in self._instruments.items() if getattr(item, "list_status", None) == "L"},
            )
            self._smallcap_cache[cache_key] = pd.DataFrame(snapshot["stocks"])
        return self._smallcap_cache[cache_key].copy()

    def _adjusted_return_map(self, lookback_days: int, signal_day: date, base_day: date) -> dict[str, float]:
        cache_key = (signal_day, int(lookback_days), base_day)
        if cache_key in self._adjusted_return_cache:
            return self._adjusted_return_cache[cache_key]
        rows = self.market.get_adjusted_close_snapshots([signal_day, base_day])
        current: dict[str, float] = {}
        previous: dict[str, float] = {}
        for code, day, value in rows:
            if value is None or float(value) <= 0:
                continue
            if day == signal_day:
                current[code] = float(value)
            elif day == base_day:
                previous[code] = float(value)
        returns = {
            code: current[code] / previous[code] - 1.0
            for code in current.keys() & previous.keys()
            if previous[code] > 0
        }
        self._adjusted_return_cache[cache_key] = returns
        return returns

    def _return_window(self, lookback_days: int) -> tuple[date, date] | None:
        if self.current_day is None:
            raise StrategyExecutionError("行业收益 API 只能在策略运行期间调用")
        days = int(lookback_days)
        if days <= 0:
            raise StrategyExecutionError("lookback_days 必须为正整数")
        signal_day = self._visible_end()
        if signal_day is None:
            return None
        signal_index = self.portal.date_index.get(signal_day)
        if signal_index is None or signal_index - days < 0:
            return None
        return signal_day, self.all_dates[signal_index - days]

    def _get_industry_returns(
        self, lookback_days: int = 60, *, exclude_st: bool = True,
        exclude_delisted: bool = True, exclude_suspended: bool = True,
        min_list_days: int = 365,
    ) -> pd.DataFrame:
        """Point-in-time equal-weight industry return ranking, ascending (largest decline first)."""
        window = self._return_window(lookback_days)
        if window is None:
            return pd.DataFrame(columns=["industry_code", "industry_name", "return", "return_pct", "member_count"])
        signal_day, base_day = window
        returns = self._adjusted_return_map(int(lookback_days), signal_day, base_day)
        mapping = self._industry_map(signal_day)
        list_cutoff = signal_day - timedelta(days=int(min_list_days)) if int(min_list_days) > 0 else None
        grouped: dict[str, list[float]] = {}
        for code, value in returns.items():
            industry_name = mapping.get(code)
            if not industry_name:
                continue
            item = self._instruments.get(code)
            name = item.name if item else code
            if exclude_st and ("ST" in name.upper() or "退" in name):
                continue
            if exclude_delisted and item is not None and getattr(item, "list_status", "L") not in {"L", None}:
                continue
            if list_cutoff is not None and item is not None and getattr(item, "list_date", None) is not None and item.list_date > list_cutoff:
                continue
            # code is present in the adjusted-close snapshot on signal_day, so
            # it necessarily traded that day; no per-stock history load needed.
            grouped.setdefault(industry_name, []).append(value)
        rows = []
        for name, values in grouped.items():
            average = sum(values) / len(values)
            rows.append({
                "industry_code": self._classification_code_by_name.get(name, ""),
                "industry_name": name, "return": average, "return_pct": round(average * 100.0, 4),
                "member_count": len(values),
            })
        return pd.DataFrame(rows).sort_values(["return", "industry_name"]).reset_index(drop=True) if rows else pd.DataFrame(columns=["industry_code", "industry_name", "return", "return_pct", "member_count"])

    def _get_industry_stock_returns(
        self, industry: str, lookback_days: int = 120, *,
        exclude_st: bool = True, exclude_delisted: bool = True,
        exclude_suspended: bool = True, min_list_days: int = 365,
    ) -> pd.DataFrame:
        """Point-in-time stock total returns inside one Shenwan L1 industry."""
        window = self._return_window(lookback_days)
        columns = ["ts_code", "name", "industry_name", "return", "return_pct"]
        if window is None:
            return pd.DataFrame(columns=columns)
        signal_day, base_day = window
        mapping = self._industry_map(signal_day)
        target_name = self._classification_by_code.get(industry, industry)
        returns = self._adjusted_return_map(int(lookback_days), signal_day, base_day)
        list_cutoff = signal_day - timedelta(days=int(min_list_days)) if int(min_list_days) > 0 else None
        rows = []
        for code, value in returns.items():
            if mapping.get(code) != target_name:
                continue
            item = self._instruments.get(code)
            name = item.name if item else code
            is_st = "ST" in name.upper() or "退" in name
            if exclude_st and is_st:
                continue
            if exclude_delisted and item is not None and getattr(item, "list_status", "L") not in {"L", None}:
                continue
            if list_cutoff is not None and item is not None and getattr(item, "list_date", None) is not None and item.list_date > list_cutoff:
                continue
            rows.append({
                "ts_code": code, "name": name, "industry_name": target_name,
                "return": value, "return_pct": round(value * 100.0, 4),
                "is_st": is_st, "list_status": getattr(item, "list_status", "L") if item else "L",
            })
        return pd.DataFrame(rows).sort_values(["return", "ts_code"]).reset_index(drop=True) if rows else pd.DataFrame(columns=columns)

    def _get_canslim_snapshot(self, min_score: int = 5) -> dict[str, Any]:
        """Run the same eight-dimension CANSLIM screen over a point-in-time cloud snapshot."""
        if self.current_day is None:
            raise StrategyExecutionError("get_canslim_snapshot 只能在策略运行期间调用")
        signal_day = self._visible_end()
        if signal_day is None:
            return {"stocks": pd.DataFrame(), "market_ok": False, "market_state": "数据不足", "top_sectors": []}
        key = (signal_day, int(min_score))
        if key not in self._canslim_cache:
            result = CanslimScreeningService(self.session).screen(
                trade_date=signal_day, min_score=int(min_score),
                instruments={code: item for code, item in self._instruments.items() if getattr(item, "list_status", None) == "L"},
            )
            meta = result.get("meta", {})
            self._canslim_cache[key] = {
                "stocks": pd.DataFrame(result.get("stocks", [])),
                "market_ok": bool(meta.get("market_ok", False)),
                "market_state": meta.get("market_state", "数据不足"),
                "top_sectors": list(meta.get("top_sectors", [])),
                "min_score": int(min_score),
            }
        return {**self._canslim_cache[key], "stocks": self._canslim_cache[key]["stocks"].copy()}

    def _get_industry_name(self, security: str) -> str:
        day = self.current_day or self.request.start_date
        return self._industry_name_for(day, security)

    def _get_industry_stocks(self, industry: str) -> list[str]:
        day = self.current_day or self.request.start_date
        code_to_name = self._industry_map(day)
        target_name = self._classification_by_code.get(industry, industry)
        return sorted(code for code, name in code_to_name.items() if name == target_name)

    def _get_industry(self, security: str, date_value: Any = None) -> dict:
        day = self._as_date(date_value) or self.current_day or self.request.start_date
        if self.current_day is not None and day > self.current_day:
            raise StrategyExecutionError(f"禁止读取未来行业成分: {day.isoformat()} 晚于当前交易日 {self.current_day.isoformat()}")
        name = self._industry_name_for(day, security)
        if not name:
            return {}
        code = self._classification_code_by_name.get(name, "")
        return {"sw_l1": {"industry_code": code, "industry_name": name}}

    def _get_current_data(self, *_args: Any, **_kwargs: Any) -> CurrentDataView:
        return CurrentDataView(self, self.current_day or self.request.start_date)

    def _price_limits(self, code: str, bar: dict[str, float] | None, day: date) -> tuple[float, float, str, bool]:
        instrument = self._instruments.get(code)
        name = instrument.name if instrument else ""
        is_st = "ST" in name.upper() or "退" in name
        if not bar or not bar.get("pre_close", 0.0):
            return float("nan"), float("nan"), name, is_st
        if instrument and instrument.list_date and self.all_dates and instrument.list_date >= self.all_dates[0]:
            sessions = sum(1 for item_day in self.all_dates if instrument.list_date <= item_day <= day)
            if sessions <= 5:
                return float("nan"), float("nan"), name, is_st
        symbol = code.split(".")[0]
        if code.endswith(".BJ") or symbol.startswith(("43", "83", "87", "92")):
            limit_rate = 0.30
        elif symbol.startswith(("300", "301", "688", "689")):
            limit_rate = 0.20
        else:
            # Historical point-in-time ST status is not persisted. Current
            # instrument names must not be projected backwards: a stock called
            # ST today may have traded normally years ago. Use board rules and
            # never infer a historical 5% limit from today's name.
            limit_rate = 0.10
        previous = Decimal(str(bar["pre_close"]))
        up = (previous * (Decimal("1") + Decimal(str(limit_rate)))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        down = (previous * (Decimal("1") - Decimal(str(limit_rate)))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return float(up), float(down), name, is_st

    def _current_snapshot(self, code: str, day: date) -> CurrentDataSnapshot:
        bar = self.portal.bar(code, day)
        high_limit, low_limit, name, is_st = self._price_limits(code, bar, day)
        if not bar:
            return CurrentDataSnapshot(True, np.nan, np.nan, np.nan, np.nan, name, is_st)
        price = self.portal.price(code, day, self.phase)
        return CurrentDataSnapshot(
            paused=False, high_limit=high_limit, low_limit=low_limit,
            last_price=price if price is not None else np.nan,
            day_open=float("nan") if self.phase == "before_open" else bar.get("open", np.nan),
            name=name, is_st=is_st,
        )

    # ------------------------------------------------------------------ execution
    def _mark_positions(self, price_field: str) -> None:
        if self.current_day is None:
            return
        for code, position in self.portfolio.positions.items():
            price = self.portal.price(code, self.current_day, price_field)
            if price is not None:
                position.last_price = price

    def _apply_corporate_actions(self, day: date) -> None:
        """Adjust shares/cost when the cumulative adjustment factor changes.

        Tushare adj_factor jumps on ex-right/ex-dividend dates. Cash execution
        uses raw prices, so leaving share counts unchanged turns a corporate
        action into a fictitious loss. We capitalise the factor ratio into
        shares and convert fractional shares to cash at the ex-right reference
        price. This preserves total-return continuity without pretending to
        know the separate cash-dividend/bonus split.
        """
        index = self.portal.date_index.get(day)
        if index is None or index == 0:
            return
        previous_day = self.all_dates[index - 1]
        for code, position in list(dict.items(self.portfolio.positions)):
            current_bar = self.portal.bar(code, day)
            previous_bar = self.portal.bar(code, previous_day)
            if not current_bar or not previous_bar or position.amount <= 0:
                continue
            previous_factor = float(previous_bar.get("factor", 1.0))
            current_factor = float(current_bar.get("factor", 1.0))
            if previous_factor <= 0 or current_factor <= previous_factor + 1e-12:
                continue
            ratio = current_factor / previous_factor
            old_amount = position.amount
            raw_new_amount = old_amount * ratio
            new_amount = int(raw_new_amount)
            if new_amount <= 0:
                continue
            fractional = raw_new_amount - new_amount
            reference_price = float(current_bar.get("pre_close") or (float(previous_bar["close"]) / ratio))
            cash_in_lieu = fractional * reference_price
            old_cost = position.avg_cost * position.amount
            position.avg_cost = old_cost / new_amount
            position.amount = new_amount
            position.closeable_amount = int(position.closeable_amount * ratio)
            position.today_bought = int(position.today_bought * ratio)
            self.portfolio.cash += cash_in_lieu
            event = {
                "date": day.isoformat(), "ts_code": code, "factor_ratio": round(ratio, 8),
                "old_amount": old_amount, "new_amount": new_amount,
                "cash_in_lieu": round(cash_in_lieu, 2),
            }
            self.corporate_actions.append(event)
            self.logger.info("除权除息调整 %s: 股数×%.6f → %d，碎股现金 %.2f", code, ratio, new_amount, cash_in_lieu)

    def _next_order(self, code: str, side: str, amount: float, style: Any = None) -> Order:
        self._order_seq += 1
        limit = getattr(style, "limit_price", None)
        return Order(
            id=self._order_seq, time=self.current_dt or datetime.combine(self.current_day or self.request.start_date, dt_time(9, 30)),
            code=code, side=side, amount=float(amount), style="limit" if limit is not None else "market",
            limit_price=float(limit) if limit is not None else None,
        )

    def _reject(self, order: Order, reason: str) -> Order:
        order.status = OrderStatus.rejected
        order.reason = reason
        self.orders.append(order)
        return order

    def _commission(self, value: float, side: str) -> float:
        rate = self.cost.open_commission if side == "buy" else self.cost.close_commission
        return round(max(value * float(rate), float(self.cost.min_commission)), 2)

    def _tax(self, value: float, side: str) -> float:
        if getattr(self.cost, "type", "stock") not in {"stock", None}:
            return 0.0
        rate = self.cost.open_tax if side == "buy" else self.cost.close_tax
        return round(value * float(rate), 2)

    def _slippage_price(self, price: float, side: str) -> float:
        return price + float(self.slippage.cost(price, side))

    @staticmethod
    def _round_price(code: str, price: float) -> float:
        digits = 3 if code[:1] in {"1", "5"} else 2
        return round(max(float(price), 0.001), digits)

    def _place_order(self, code: str, delta_units: float, style: Any = None) -> Order | None:
        if self.current_day is None:
            raise StrategyExecutionError("下单函数只能在策略回调运行期间调用")
        if abs(delta_units) < 1:
            return None
        side = "buy" if delta_units > 0 else "sell"
        order = self._next_order(code, side, abs(delta_units), style)
        if self.phase not in {"open", "close"}:
            return self._reject(order, "当前时点不撮合；开盘前和收盘后订单在当前日频引擎中不入队")
        bar = self.portal.bar(code, self.current_day)
        if not bar or bar.get("open", 0.0) <= 0 or bar.get("close", 0.0) <= 0:
            return self._reject(order, "停牌或当日无有效行情")
        if bar.get("volume", 0.0) <= 0:
            return self._reject(order, "当日成交量为零")
        base_price = self.portal.price(code, self.current_day, self.phase)
        if base_price is None or base_price <= 0:
            return self._reject(order, "停牌或当前时点无有效行情")
        high_limit, low_limit, _name, _is_st = self._price_limits(code, bar, self.current_day)

        limit = order.limit_price
        if limit is not None:
            open_price, high, low = bar["open"], bar["high"], bar["low"]
            price: float | None = None
            if side == "buy":
                if open_price <= limit + 1e-9:
                    price = open_price
                elif self.phase == "close" and low <= limit + 1e-9:
                    price = limit
            else:
                if open_price >= limit - 1e-9:
                    price = open_price
                elif self.phase == "close" and high >= limit - 1e-9:
                    price = limit
            if price is None:
                return self._reject(order, "限价未触及，未成交")
            price = self._round_price(code, price)
            if side == "buy" and math.isfinite(high_limit) and price > high_limit + 1e-9:
                return self._reject(order, "买入价高于涨停价")
            if side == "sell" and math.isfinite(low_limit) and price < low_limit - 1e-9:
                return self._reject(order, "卖出价低于跌停价")
        else:
            candidate = self._slippage_price(base_price, side)
            if side == "buy" and math.isfinite(high_limit) and candidate > high_limit + 1e-9:
                return self._reject(order, "涨停或滑点后价格超过涨停价，无法买入")
            if side == "sell" and math.isfinite(low_limit) and candidate < low_limit - 1e-9:
                return self._reject(order, "跌停或滑点后价格低于跌停价，无法卖出")
            price = self._round_price(code, candidate)

        volume_cap = int(bar.get("volume", 0.0) * self.volume_ratio // 100) * 100
        position = self.portfolio.positions.get(code)
        if side == "buy":
            want = min(int(abs(delta_units) // 100) * 100, volume_cap)
            affordable = int(self.portfolio.cash // (price * 100)) * 100 if price > 0 else 0
            want = min(want, affordable)
            if want <= 0:
                return self._reject(order, "资金不足、数量不足一手或超过成交量上限")
            value = want * price
            fee = self._commission(value, "buy")
            if position is None:
                position = Position(code=code, last_price=base_price, init_time=order.time)
                self.portfolio.positions[code] = position
            total_cost = position.avg_cost * position.amount + value + fee
            position.amount += want
            position.today_bought += want
            position.avg_cost = total_cost / position.amount if position.amount else 0.0
            position.last_price = base_price
            self.portfolio.cash -= value + fee
            commission, tax, pnl = fee, 0.0, 0.0
        else:
            if position is None or position.amount <= 0:
                return self._reject(order, "无持仓")
            want = int(min(float(abs(delta_units)), position.closeable_amount, volume_cap))
            if want >= 100:
                want = want // 100 * 100
            elif want < position.amount:
                want = 0
            if want <= 0:
                return self._reject(order, "T+1可卖数量不足或不符合零股清仓规则")
            value = want * price
            commission, tax = self._commission(value, "sell"), self._tax(value, "sell")
            pnl = (price - position.avg_cost) * want
            position.amount -= want
            position.closeable_amount -= want
            position.last_price = base_price
            if position.amount <= 0:
                self.portfolio.positions.pop(code, None)
            self.portfolio.cash += value - commission - tax

        self._trade_seq += 1
        order.price, order.filled, order.status = price, want, OrderStatus.held
        self.orders.append(order)
        self.trades.append(Trade(
            order.time, code, side, price, want, commission=commission, tax=tax,
            order_id=order.id, pnl=pnl, trade_id=self._trade_seq,
        ))
        return order

    def _order(self, security: str, amount: float, style: Any = None, **_kwargs: Any) -> Order | None:
        return self._place_order(normalize_security(security), float(amount), style)

    def _order_value_api(self, security: str, value: float, style: Any = None, **_kwargs: Any) -> Order | None:
        code = normalize_security(security)
        price = self.portal.price(code, self.current_day, self.phase) if self.current_day else None
        return None if not price else self._place_order(code, float(value) / price, style)

    def _order_target_value(self, security: str, target_value: float, style: Any = None, **_kwargs: Any) -> Order | None:
        code = normalize_security(security)
        price = self.portal.price(code, self.current_day, self.phase) if self.current_day else None
        if not price:
            return None
        position = self.portfolio.positions.get(code)
        current = position.amount * price if position else 0.0
        return self._place_order(code, (float(target_value) - current) / price, style)

    def _order_target(self, security: str, amount: float, style: Any = None, **_kwargs: Any) -> Order | None:
        code = normalize_security(security)
        position = self.portfolio.positions.get(code)
        current = position.amount if position else 0
        return self._place_order(code, float(amount) - current, style)

    def _order_target_percent(self, security: str, percent: float, style: Any = None, **_kwargs: Any) -> Order | None:
        return self._order_target_value(security, self.portfolio.total_value * float(percent), style)

    def _get_trades(self) -> dict[int, Trade]:
        return {trade.trade_id: trade for trade in self.trades if trade.trade_id is not None}

    def _get_orders(self, order_id: int | None = None, security: str | None = None, status: Any = None) -> dict[int, Order]:
        code = normalize_security(security) if security is not None else None
        return {
            order.id: order for order in self.orders
            if (order_id is None or order.id == order_id)
            and (code is None or order.code == code)
            and (status is None or order.status == status or str(order.status) == str(status))
        }

    def _get_open_orders(self) -> dict[int, Order]:
        return {order.id: order for order in self.orders if order.status == OrderStatus.open}

    def _cancel_order(self, order: Any) -> Order | None:
        order_id = getattr(order, "id", order)
        for item in self.orders:
            if item.id == order_id and item.status == OrderStatus.open:
                item.status = OrderStatus.canceled
                item.reason = "用户撤单"
                return item
        return None

    # ------------------------------------------------------------------ strategy runtime
    def _namespace(self, tree: ast.Module) -> dict[str, Any]:
        safe_builtins = {
            "__import__": _runtime_import,
            "abs": abs, "all": all, "any": any, "bool": bool, "chr": chr, "dict": dict,
            "divmod": divmod, "enumerate": enumerate, "filter": filter, "float": float, "format": format,
            "int": int, "isinstance": isinstance, "issubclass": issubclass, "len": len, "list": list,
            "map": map, "max": max, "min": min, "ord": ord, "pow": pow, "print": self._log_print,
            "range": range, "round": round, "set": set, "sorted": sorted, "str": str, "sum": sum,
            "tuple": tuple, "zip": zip, "Exception": Exception, "ValueError": ValueError,
            "TypeError": TypeError, "KeyError": KeyError, "IndexError": IndexError,
            "ZeroDivisionError": ZeroDivisionError,
        }
        namespace: dict[str, Any] = {
            "__builtins__": safe_builtins,
            "math": math, "statistics": statistics, "np": np, "pd": pd,
            "datetime": datetime_module, "date": date, "timedelta": timedelta, "isnan": np.isnan,
            "g": self.g, "log": self.logger,
            "run_daily": self._run_daily, "run_weekly": self._run_weekly, "run_monthly": self._run_monthly,
            "unschedule_all": self._unschedule_all,
            "set_benchmark": self._set_benchmark, "set_option": self._set_option,
            "set_order_cost": self._set_order_cost, "set_commission": self._set_order_cost,
            "set_slippage": self._set_slippage, "set_universe": self._set_universe,
            "inout_cash": self._inout_cash, "disable_cache": self._disable_cache,
            "send_message": self._send_message, "enable_profile": self.enable_profile,
            "FixedSlippage": FixedSlippage, "PriceRelatedSlippage": PriceRelatedSlippage,
            "StepRelatedSlippage": StepRelatedSlippage, "OrderCost": OrderCost,
            "MarketOrderStyle": MarketOrderStyle, "LimitOrderStyle": LimitOrderStyle,
            "OrderStatus": OrderStatus,
            "attribute_history": self._attribute_history, "get_price": self._get_price,
            "history": self._history,
            "get_industry_name": self._get_industry_name, "get_industry": self._get_industry,
            "get_industry_stocks": self._get_industry_stocks,
            "get_all_securities": self._get_all_securities, "get_security_info": self._get_security_info,
            "get_trade_days": self._get_trade_days, "get_all_trade_days": self._get_all_trade_days,
            "get_current_data": self._get_current_data, "record": self._record,
            "get_smallcap_candidates": self._get_smallcap_candidates,
            "get_industry_returns": self._get_industry_returns,
            "get_industry_stock_returns": self._get_industry_stock_returns,
            "get_canslim_snapshot": self._get_canslim_snapshot,
            "order": self._order, "order_value": self._order_value_api,
            "order_target": self._order_target, "order_target_value": self._order_target_value,
            "order_target_percent": self._order_target_percent,
            "get_trades": self._get_trades, "get_orders": self._get_orders,
            "get_open_orders": self._get_open_orders, "cancel_order": self._cancel_order,
        }
        exec(compile(tree, "<dovish_strategy>", "exec"), namespace, namespace)
        if not callable(namespace.get("initialize")):
            raise StrategyExecutionError("策略必须定义 initialize(context)")
        return namespace

    def _benchmark_prices(self) -> dict[date, float]:
        rows = self.market.get_index_daily(self.benchmark_code, self.request.start_date, self.request.end_date)
        prices = {row.trade_date: float(row.close_points) for row in rows if row.close_points is not None}
        if prices:
            return prices
        bars = self.portal._load(self.benchmark_code)
        return {
            day: float(bar["close"] * bar.get("factor", 1.0))
            for day, bar in bars.items()
            if self.request.start_date <= day <= self.request.end_date and bar.get("close", 0.0) > 0
        }

    def run(self) -> dict[str, Any]:
        tree = validate_strategy_ast(self.request.code)
        namespace = self._namespace(tree)
        self.current_day = self.request.start_date
        self.phase = "before_open"
        self.current_dt = datetime.combine(self.request.start_date, dt_time(9, 0))
        self.context.current_dt = self.current_dt
        try:
            namespace["initialize"](self.context)
            for hook_name in ("after_code_changed", "process_initialize"):
                hook = namespace.get(hook_name)
                if callable(hook):
                    hook(self.context)
        except StrategyExecutionError:
            raise
        except Exception as exc:
            raise StrategyExecutionError(f"initialize 执行失败: {type(exc).__name__}: {exc}") from exc
        trade_days = self.trade_days
        if not trade_days:
            raise StrategyExecutionError("回测区间内没有交易数据")

        benchmark_prices = self._benchmark_prices()
        benchmark_base = next((benchmark_prices[day] for day in trade_days if day in benchmark_prices), None)
        benchmark_last: float | None = None
        equity_curve: list[dict[str, Any]] = []
        hooks: dict[str, Callable | None] = {
            name: namespace.get(name) if callable(namespace.get(name)) else None
            for name in ("before_trading_start", "handle_data", "after_trading_end")
        }

        total_trade_days = len(trade_days)
        for day_index, day in enumerate(trade_days, start=1):
            self.current_day = day
            self.portfolio.new_day()
            self._apply_corporate_actions(day)
            events: list[tuple[dt_time, int, int, str, Any]] = []
            for task in self.tasks:
                if day in task.dates:
                    events.append((task.at, 0, task.seq, "task", task.func))
            if hooks["before_trading_start"]:
                events.append((self.HOOK_BEFORE_TRADING, 1, 5000, "before_trading_start", hooks["before_trading_start"]))
            if hooks["handle_data"]:
                events.append((self.HOOK_HANDLE_DATA, 1, 6000, "handle_data", hooks["handle_data"]))
            if hooks["after_trading_end"]:
                events.append((self.HOOK_AFTER_TRADING, 1, 7000, "after_trading_end", hooks["after_trading_end"]))
            events.sort(key=lambda item: (item[0], item[1], item[2]))
            marked_open = False
            marked_close = False
            try:
                for at, _priority, _seq, kind, callback in events:
                    self.current_dt = datetime.combine(day, at)
                    self.context.current_dt = self.current_dt
                    self.phase = phase_for_time(at)
                    if self.phase == "open" and not marked_open:
                        self._mark_positions("open")
                        marked_open = True
                    if self.phase in {"close", "after_close"} and not marked_close:
                        self._mark_positions("close")
                        marked_close = True
                    if kind == "handle_data":
                        callback(self.context, self._get_current_data())
                    else:
                        callback(self.context)
                self.phase = "close"
                self.current_dt = datetime.combine(day, dt_time(15, 0))
                self.context.current_dt = self.current_dt
                self._mark_positions("close")
            except StrategyExecutionError:
                raise
            except Exception as exc:
                clock = self.current_dt.strftime("%H:%M:%S") if self.current_dt else ""
                raise StrategyExecutionError(f"策略在 {day.isoformat()} {clock} 执行失败: {type(exc).__name__}: {exc}") from exc

            self.context.previous_date = day
            if day in benchmark_prices:
                benchmark_last = benchmark_prices[day]
            benchmark_equity = (
                float(self.request.initial_capital) * benchmark_last / benchmark_base
                if benchmark_base and benchmark_last is not None else None
            )
            equity_curve.append({
                "date": day.isoformat(), "equity": round(self.portfolio.total_value, 2),
                "cash": round(self.portfolio.cash, 2),
                "holdings_value": round(self.portfolio.total_value - self.portfolio.cash, 2),
                "benchmark_equity": round(benchmark_equity, 2) if benchmark_equity is not None else None,
            })
            if self.progress_callback is not None:
                self.progress_callback(day_index, total_trade_days, day, self.portfolio.total_value)

        self.phase = "after_close"
        self.current_dt = datetime.combine(trade_days[-1], dt_time(15, 30))
        self.context.current_dt = self.current_dt
        dates = [date.fromisoformat(item["date"]) for item in equity_curve]
        raw_equity = [float(item["equity"]) for item in equity_curve]
        aligned_benchmark = [item["benchmark_equity"] for item in equity_curve]
        metrics = performance_metrics(
            raw_equity, dates, risk_free_rate=self.request.risk_free_rate,
            initial_equity=float(self.request.initial_capital),
            benchmark_equity=aligned_benchmark if all(value is not None for value in aligned_benchmark) else None,
        )
        benchmark_values = [float(item["benchmark_equity"]) for item in equity_curve if item["benchmark_equity"] is not None]
        benchmark_dates = [day for day, item in zip(dates, equity_curve) if item["benchmark_equity"] is not None]
        benchmark_metrics = performance_metrics(
            benchmark_values, benchmark_dates, risk_free_rate=self.request.risk_free_rate,
        ) if len(benchmark_values) >= 2 else None
        single_side_traded = sum(trade.value for trade in self.trades) / 2.0
        average_assets = sum(raw_equity) / len(raw_equity) if raw_equity else 0.0
        turnover_total = single_side_traded / average_assets if average_assets > 0 else 0.0
        excess_cumulative = metrics.get("geometric_excess_return_pct")
        if excess_cumulative is None and metrics["cumulative_return_pct"] is not None and benchmark_metrics and benchmark_metrics["cumulative_return_pct"] is not None:
            excess_cumulative = round(metrics["cumulative_return_pct"] - benchmark_metrics["cumulative_return_pct"], 4)
        metrics.update({
            "trade_count": len(self.trades),
            "order_count": len(self.orders),
            "rejected_order_count": sum(order.status == OrderStatus.rejected for order in self.orders),
            "turnover_total_pct": round(turnover_total * 100, 3),
            "turnover_annual_x": round(turnover_total * 250.0 / len(equity_curve), 3) if equity_curve else 0.0,
            "benchmark": benchmark_metrics,
            "excess_cumulative_return_pct": excess_cumulative,
        })
        return {
            "status": "ok", "strategy": "custom_script",
            "request": self.request.model_dump(mode="json", exclude={"code"}),
            "backtest_start": trade_days[0].isoformat(), "backtest_end": trade_days[-1].isoformat(),
            "metrics": metrics, "equity_curve": equity_curve,
            "trades": [
                {
                    "date": trade.time.date().isoformat(), "time": trade.time.isoformat(), "ts_code": trade.code,
                    "name": self._instruments[trade.code].name if trade.code in self._instruments else trade.code,
                    "industry": self._industry_name_for(trade.time.date(), trade.code),
                    "side": "BUY" if trade.side == "buy" else "SELL", "price": round(trade.price, 4),
                    "quantity": trade.amount, "amount": round(trade.value, 2), "commission": trade.commission,
                    "tax": trade.tax, "cost": round(trade.commission + trade.tax, 2),
                    "pnl": round(trade.pnl, 2), "order_id": trade.order_id,
                    "trade_id": trade.trade_id, "reason": "strategy_order",
                }
                for trade in self.trades
            ],
            "orders": [
                {
                    "order_id": order.id, "time": order.time.isoformat(), "ts_code": order.code,
                    "side": order.side, "amount": order.amount, "price": order.price,
                    "filled": order.filled, "status": str(order.status), "reason": order.reason,
                    "style": order.style, "limit_price": order.limit_price,
                }
                for order in self.orders
            ],
            "logs": self.logs[-200:], "records": self.records, "corporate_actions": self.corporate_actions,
            "open_positions": [
                {
                    "ts_code": code, "name": self._instruments[code].name if code in self._instruments else code,
                    "industry": self._industry_name_for(trade_days[-1], code), "units": position.amount,
                    "last_mark": round(position.last_price, 6),
                }
                for code, position in dict.items(self.portfolio.positions)
            ],
            "assumptions": [
                "自研日频事件驱动：run_daily/run_weekly/run_monthly；weekday/monthday 为周期内第n个交易日，负数从末尾计数",
                "生命周期按时间执行：run_* 优先于同刻钩子；before_trading_start=09:20、handle_data=09:30、after_trading_end=15:10",
                "当前沙箱为AST受限进程内执行：仅放行 jqdata/numpy/pandas/math/statistics/datetime 兼容导入；禁止 while/class/文件/网络/动态执行",
                "按未复权真实价格和整数股撮合；买入100股整手、T+1、成交量参与率、最低佣金、卖出印花税与滑点均已计入",
                "涨跌停按昨收及板块规则推算（主板10%、双创20%、北交所30%，上市前5个交易日不限制）；不拿今天的ST名称回推历史5%涨跌停，历史ST时点状态尚未单独建表",
                "日频数据无法还原分钟路径：盘中任意 HH:MM 任务按开盘价与开盘成交量撮合；限价单仅在开盘或收盘回调按当日高低价判断",
                "attribute_history 返回当前日之前的日线，默认前复权；get_price 可通过 fq=None/pre/qfq/post/hfq 取数，并受当前时点可见范围约束",
                "复权因子变化时按比例调整持股数、成本并将碎股折入现金，以保持总回报连续；未拆分现金分红与送转明细，也未处理配股、分钟/tick、融资融券和期货",
            ],
        }
