from __future__ import annotations

from datetime import date, datetime, time as dt_time
from types import SimpleNamespace

import math
import pandas as pd
import pytest

from app.backtest import script_runtime as module
from app.backtest.metrics import benchmark_relative_metrics, performance_metrics
from app.backtest.script_contracts import ScriptBacktestRequest
from app.backtest.script_runtime import (
    LimitOrderStyle,
    OrderStatus,
    StrategyExecutionError,
    StrategyRuntime,
    normalize_security,
    parse_schedule_time,
    validate_strategy_ast,
)


D1 = date(2026, 1, 5)
D2 = date(2026, 1, 6)


def bar_row(
    code: str, day: date, *, previous: float, open_price: float, high: float,
    low: float, close: float, volume: float = 100_000, amount: float = 1_000_000,
    factor: float = 1.0,
) -> tuple:
    return (code, day, open_price, high, low, close, previous, volume, amount, factor)


class FakeMarket:
    def __init__(self, rows: list[tuple], benchmark: dict[date, float] | None = None):
        self.rows = rows
        self.benchmark = benchmark or {}

    def existing_trade_dates(self, _dataset: str, start: date, end: date) -> set[date]:
        return {row[1] for row in self.rows if start <= row[1] <= end}

    def get_trading_bars_for_codes(self, codes: list[str], start: date, end: date) -> list[tuple]:
        wanted = set(codes)
        return [row for row in self.rows if row[0] in wanted and start <= row[1] <= end]

    def get_index_daily(self, _code: str, start: date, end: date):
        return [SimpleNamespace(trade_date=day, close_points=value) for day, value in self.benchmark.items() if start <= day <= end]

    def get_adjusted_close_snapshots(self, trade_dates: list[date]) -> list[tuple]:
        wanted = set(trade_dates)
        return [(row[0], row[1], float(row[5]) * float(row[9])) for row in self.rows if row[1] in wanted]


class FakeMetadata:
    def __init__(self, instruments: list[SimpleNamespace]):
        self.instruments = instruments

    def list_instruments(self, asset_type: str | None = None) -> list[SimpleNamespace]:
        return self.instruments


class FakeIndustry:
    def industry_map_as_of(self, _day: date) -> dict[str, str]:
        return {"600000.SH": "银行"}

    def list_classifications(self):
        return [SimpleNamespace(index_code="801780.SI", industry_name="银行")]


def build_runtime(
    monkeypatch: pytest.MonkeyPatch,
    rows: list[tuple],
    *,
    code: str = "def initialize(context):\n    pass\n",
    start: date = D1,
    end: date = D2,
    initial_capital: float = 100_000,
    commission_bps: float = 3,
    stamp_duty_sell_bps: float = 5,
    slippage_bps: float = 0,
    min_commission: float = 5,
    volume_ratio: float = 0.25,
    name: str = "浦发银行",
    list_date: date = date(2020, 1, 1),
    benchmark: dict[date, float] | None = None,
) -> StrategyRuntime:
    market = FakeMarket(rows, benchmark)
    metadata = FakeMetadata([
        SimpleNamespace(ts_code="600000.SH", name=name, list_date=list_date, delist_date=None),
    ])
    monkeypatch.setattr(module, "SqlMarketRepository", lambda _session: market)
    monkeypatch.setattr(module, "SqlMetadataRepository", lambda _session: metadata)
    monkeypatch.setattr(module, "SqlIndustryRepository", lambda _session: FakeIndustry())
    request = ScriptBacktestRequest(
        code=code, start_date=start, end_date=end, initial_capital=initial_capital,
        commission_bps=commission_bps, stamp_duty_sell_bps=stamp_duty_sell_bps,
        slippage_bps=slippage_bps, min_commission=min_commission, volume_ratio=volume_ratio,
        benchmark_code="600000.SH",
    )
    return StrategyRuntime(None, request)  # type: ignore[arg-type]


def at_open(runtime: StrategyRuntime, day: date) -> None:
    runtime.current_day = day
    runtime.current_dt = datetime.combine(day, dt_time(9, 30))
    runtime.phase = "open"


def test_security_code_normalization_supports_joinquant_suffixes():
    assert normalize_security("600000.XSHG") == "600000.SH"
    assert normalize_security("000001.XSHE") == "000001.SZ"
    assert normalize_security("920001.XBSE") == "920001.BJ"
    assert normalize_security("SH600519") == "600519.SH"


def test_schedule_time_parser_matches_joinquant_clock_expressions():
    assert parse_schedule_time("open") == dt_time(9, 30)
    assert parse_schedule_time("open-30m") == dt_time(9, 0)
    assert parse_schedule_time("close+1h30m") == dt_time(16, 30)
    assert parse_schedule_time("09:35") == dt_time(9, 35)
    with pytest.raises(StrategyExecutionError):
        parse_schedule_time("tomorrow")


def test_ast_compat_imports_are_allowed_but_other_imports_stay_blocked():
    source = "from jqdata import *\nimport numpy as np\nimport pandas as pd\nfrom datetime import timedelta\nimport datetime\ndef initialize(context):\n    pass\n"
    validate_strategy_ast(source)
    for bad in ("import os\ndef initialize(context):\n    pass", "from pathlib import Path\ndef initialize(context):\n    pass"):
        with pytest.raises(StrategyExecutionError):
            validate_strategy_ast(bad)


def test_joinquant_execution_lots_t_plus_one_volume_cap_min_commission_and_tax(monkeypatch):
    rows = [
        bar_row("600000.SH", D1, previous=10, open_price=10, high=10.5, low=9.8, close=10.2, volume=400),
        bar_row("600000.SH", D2, previous=10.2, open_price=11, high=11.2, low=10.8, close=11, volume=100_000),
    ]
    runtime = build_runtime(monkeypatch, rows)
    at_open(runtime, D1)
    bought = runtime._order("600000.XSHG", 1_000)
    assert bought is not None and bought.filled == 100  # both one-lot rounding and 25% of 400 shares
    assert bought.price == 10
    assert runtime.trades[0].commission == 5.0  # 1000 * 0.03% = 0.3, raised to the 5 yuan minimum
    assert runtime.portfolio.cash == pytest.approx(100_000 - 1_000 - 5)
    assert runtime.portfolio.positions["600000.SH"].closeable_amount == 0
    assert runtime.portfolio.positions["600000.SH"].last_price == 10  # never look ahead to the close

    blocked = runtime._order("600000.SH", -100)
    assert blocked is not None and blocked.status == OrderStatus.rejected
    assert "T+1" in blocked.reason
    assert len(runtime.trades) == 1

    runtime.portfolio.new_day()
    at_open(runtime, D2)
    sold = runtime._order("600000.SH", -100)
    assert sold is not None and sold.filled == 100 and sold.price == 11
    assert runtime.trades[1].commission == 5.0
    assert runtime.trades[1].tax == 0.55
    assert runtime.trades[1].pnl == pytest.approx((11 - 10.05) * 100)
    assert runtime.portfolio.cash == pytest.approx(100_089.45)
    assert "600000.SH" not in runtime.portfolio.positions


def test_limit_orders_follow_open_and_close_daily_bar_rules(monkeypatch):
    rows = [bar_row("600000.SH", D1, previous=10, open_price=10, high=10.5, low=9.8, close=10.2)]
    runtime = build_runtime(monkeypatch, rows)
    at_open(runtime, D1)
    missed = runtime._order("600000.SH", 100, LimitOrderStyle(9.9))
    assert missed is not None and missed.status == OrderStatus.rejected
    assert missed.reason == "限价未触及，未成交"

    runtime = build_runtime(monkeypatch, rows)
    at_open(runtime, D1)
    touched = runtime._order("600000.SH", 100, LimitOrderStyle(10.1))
    assert touched is not None and touched.filled == 100 and touched.price == 10

    runtime = build_runtime(monkeypatch, rows)
    runtime.current_day = D1
    runtime.current_dt = datetime.combine(D1, dt_time(15, 0))
    runtime.phase = "close"
    close_touch = runtime._order("600000.SH", 100, LimitOrderStyle(10.0))
    assert close_touch is not None and close_touch.filled == 100 and close_touch.price == 10.0


def test_market_order_is_rejected_when_slippage_crosses_limit_up_and_limits_by_board(monkeypatch):
    rows = [bar_row("600000.SH", D1, previous=10, open_price=11, high=11, low=11, close=11)]
    runtime = build_runtime(monkeypatch, rows, slippage_bps=100)
    at_open(runtime, D1)
    rejected = runtime._order("600000.SH", 100)
    assert rejected is not None and rejected.status == OrderStatus.rejected
    assert "涨停" in rejected.reason

    snapshot_bar = runtime.portal.bar("600000.SH", D1)
    runtime._instruments["600000.SH"].name = "ST测试"
    # Current ST names must not rewrite historical limits: main board stays 10%.
    assert runtime._price_limits("600000.SH", snapshot_bar, D1)[:2] == (11.0, 9.0)
    runtime._instruments["300001.SZ"] = SimpleNamespace(name="创业板", list_date=date(2020, 1, 1))
    assert runtime._price_limits("300001.SZ", snapshot_bar, D1)[:2] == (12.0, 8.0)
    runtime._instruments["830001.BJ"] = SimpleNamespace(name="北交所", list_date=date(2020, 1, 1))
    assert runtime._price_limits("830001.BJ", snapshot_bar, D1)[:2] == (13.0, 7.0)
    runtime._instruments["600000.SH"] = SimpleNamespace(name="新股", list_date=D1)
    assert all(math.isnan(value) for value in runtime._price_limits("600000.SH", snapshot_bar, D1)[:2])

    # Regression for ST联光 600363 on 2026-10-08: a historical -10% open was
    # falsely rejected because today's instrument name says ST. Board-rule buy
    # must remain fillable even when the open is below an inferred 5% band.
    down_rows = [bar_row("600363.SH", D1, previous=12.2, open_price=10.98, high=10.98, low=10.98, close=10.98)]
    st_runtime = build_runtime(monkeypatch, down_rows, name="ST联光")
    at_open(st_runtime, D1)
    filled = st_runtime._order("600363.SH", 1000)
    assert filled is not None and filled.filled == 1000 and filled.price == 10.98


def test_metrics_include_initial_capital_as_day_zero_and_use_joinquant_250_day_year():
    dates = [D1, D2]
    metrics = performance_metrics([90, 99], dates, initial_equity=100)
    assert metrics["observations"] == 2
    assert metrics["cumulative_return_pct"] == -1.0
    assert metrics["max_drawdown_pct"] == 10.0
    assert metrics["max_drawdown_start"] is None
    assert metrics["max_drawdown_trough"] == dates[0].isoformat()
    assert metrics["win_days"] == 1 and metrics["loss_days"] == 1

    relative = benchmark_relative_metrics([100, 150, 300, 225], [100, 125, 187.5, 164.0625])
    assert relative["beta"] == pytest.approx(2.0)
    assert relative["excess_return"] == pytest.approx(225 / 164.0625 - 1)
    assert relative["alpha"] is not None


def test_attribute_history_get_price_and_history_respect_fq_and_future_boundary(monkeypatch):
    d0 = date(2026, 1, 2)
    rows = [
        bar_row("600000.SH", d0, previous=9.8, open_price=9.9, high=10.1, low=9.8, close=10, factor=1),
        bar_row("600000.SH", D1, previous=10, open_price=10.2, high=11.2, low=10.1, close=11, factor=2),
        bar_row("600000.SH", D2, previous=11, open_price=11.1, high=12.2, low=11, close=12, factor=3),
    ]
    runtime = build_runtime(monkeypatch, rows)
    runtime.current_day = D1
    runtime.current_dt = datetime.combine(D1, dt_time(9, 30))
    runtime.phase = "open"

    raw = runtime._attribute_history("600000.XSHG", 1, ["close"], fq=None)
    post = runtime._attribute_history("600000.SH", 1, ["close"], fq="post")
    pre = runtime._attribute_history("600000.SH", 1, ["close"], fq="pre")
    assert raw.iloc[-1]["close"] == pytest.approx(10)
    assert post.iloc[-1]["close"] == pytest.approx(10)
    assert pre.iloc[-1]["close"] == pytest.approx(5)  # 10 * factor(1) / factor_as_of(D1)=2

    opening = runtime._get_price("600000.SH", end_date=D2, count=1, fq="post")
    assert opening.index[-1].date() == d0  # cannot see today's close at 09:30
    closing_runtime = build_runtime(monkeypatch, rows)
    closing_runtime.current_day = D1
    closing_runtime.current_dt = datetime.combine(D1, dt_time(15, 0))
    closing_runtime.phase = "close"
    visible = closing_runtime._get_price("600000.SH", end_date=D2, count=2, fq="post")
    assert [item.date() for item in visible.index] == [d0, D1]
    assert visible["close"].tolist() == pytest.approx([10.0, 22.0])
    assert int((visible.index < pd.Timestamp(D1)).sum()) == 1

    wide = closing_runtime._history(2, "1d", "close", security_list=["600000.SH"], fq="post")
    assert list(wide.columns) == ["600000.SH"]
    assert wide["600000.SH"].tolist() == pytest.approx([10.0])


def test_full_script_run_lifecycle_order_outputs_and_metrics(monkeypatch):
    d0 = date(2026, 1, 2)
    rows = [
        bar_row("600000.SH", d0, previous=9.8, open_price=9.9, high=10.1, low=9.8, close=10, factor=1),
        bar_row("600000.SH", D1, previous=10, open_price=10, high=10.2, low=9.9, close=10.1, factor=1),
        bar_row("600000.SH", D2, previous=10.1, open_price=10.1, high=11.1, low=10, close=11, factor=1),
    ]
    strategy = """from jqdata import *

def initialize(context):
    g.seen = []
    set_option('order_volume_ratio', 0.25)
    record(nav0=context.portfolio.total_value)
    run_daily(buy, time='open')

def before_trading_start(context):
    g.seen.append(('before', context.current_dt.strftime('%H:%M')))

def buy(context):
    g.seen.append(('buy', context.current_dt.strftime('%H:%M')))
    if len(context.portfolio.positions) == 0:
        order_value('600000.XSHG', 10000)

def handle_data(context, data):
    g.seen.append(('handle', context.current_dt.strftime('%H:%M'), data['600000.XSHG'].last_price))

def after_trading_end(context):
    g.seen.append(('after', context.current_dt.strftime('%H:%M')))
    log.info('positions=%d', len(context.portfolio.positions))
"""
    runtime = build_runtime(monkeypatch, rows, code=strategy, benchmark={D1: 1000.0, D2: 1010.0})
    result = runtime.run()
    assert result["status"] == "ok"
    assert len(result["trades"]) == 1
    assert result["trades"][0]["quantity"] == 1000
    assert result["trades"][0]["commission"] == 5.0
    assert result["metrics"]["order_count"] == 1
    assert result["metrics"]["rejected_order_count"] == 0
    assert result["metrics"]["cumulative_return_pct"] == pytest.approx(0.995)
    assert result["metrics"]["max_drawdown_pct"] == 0.0
    assert result["metrics"]["alpha_annual_pct"] is not None
    assert result["equity_curve"][-1]["equity"] == 100_995.0
    assert result["records"][0]["nav0"] == 100_000.0
    assert any("positions=1" in item for item in result["logs"])
    day_one = [item for item in runtime.g.seen if item[0] in {"before", "buy", "handle", "after"}][:4]
    assert day_one == [
        ("before", "09:20"),
        ("buy", "09:30"),
        ("handle", "09:30", 10.0),
        ("after", "15:10"),
    ]


def test_smallcap_candidate_api_uses_previous_day_cloud_snapshot_without_momentum(monkeypatch):
    d0 = date(2026, 1, 2)
    rows = [
        bar_row("600000.SH", d0, previous=10, open_price=10, high=10, low=10, close=10),
        bar_row("600000.SH", D1, previous=10, open_price=10, high=10, low=10, close=10),
    ]
    captured: dict = {}

    class FakeSmallcapService:
        def __init__(self, _session):
            pass

        def screen(self, **kwargs):
            captured.update(kwargs)
            return {"stocks": [{"ts_code": "600000.SH", "total_mv": 42.0, "price": 8.5, "revenue": 3.0, "n_income": 0.2, "cut_profit": 0.15}]}

    monkeypatch.setattr(module, "SmallcapScreeningService", FakeSmallcapService)
    runtime = build_runtime(monkeypatch, rows)
    runtime.current_day = D1
    runtime.current_dt = datetime.combine(D1, dt_time(9, 30))
    runtime.phase = "open"
    frame = runtime._get_smallcap_candidates()
    assert captured["trade_date"] == d0  # 09:30 sees only the previous completed session
    assert captured["include_factors"] is False
    assert frame.iloc[0]["total_mv"] == 42.0 and frame.iloc[0]["cut_profit"] == 0.15
    assert not {"f1_momentum", "f2_slope_diff", "score1", "score2"} & set(frame.columns)


def test_industry_return_apis_rank_equal_weight_decline_and_internal_stock_drop(monkeypatch):
    d0, d2, d3 = date(2026, 1, 2), date(2026, 1, 6), date(2026, 1, 7)
    rows = [
        bar_row("600000.SH", d0, previous=10, open_price=10, high=10, low=10, close=10),
        bar_row("600000.SH", D1, previous=10, open_price=10, high=10, low=10, close=10),
        bar_row("600000.SH", d2, previous=10, open_price=10, high=10, low=10, close=10),
        bar_row("600000.SH", d3, previous=10, open_price=8, high=8, low=8, close=8),
        bar_row("000001.SZ", D1, previous=10, open_price=10, high=10, low=10, close=10),
        bar_row("000001.SZ", d3, previous=10, open_price=9, high=9, low=9, close=9),
        bar_row("600010.SH", D1, previous=10, open_price=10, high=10, low=10, close=10),
        bar_row("600010.SH", d3, previous=10, open_price=7, high=7, low=7, close=7),
        bar_row("000002.SZ", D1, previous=10, open_price=10, high=10, low=10, close=10),
        bar_row("000002.SZ", d3, previous=10, open_price=8, high=8, low=8, close=8),
    ]
    runtime = build_runtime(monkeypatch, rows, start=D1, end=d3)
    runtime.current_day = d3
    runtime.phase = "close"
    runtime._industry_map = lambda _day: {"600000.SH": "银行", "000001.SZ": "银行", "600010.SH": "煤炭", "000002.SZ": "煤炭"}
    runtime._classification_by_code = {"801780.SI": "银行", "801930.SI": "煤炭"}
    runtime._classification_code_by_name = {"银行": "801780.SI", "煤炭": "801930.SI"}
    industries = runtime._get_industry_returns(2)
    assert industries.iloc[0]["industry_name"] == "煤炭"
    assert industries.iloc[0]["return_pct"] == pytest.approx(-25.0)
    assert industries.iloc[1]["return_pct"] == pytest.approx(-15.0)
    stocks = runtime._get_industry_stock_returns("801930.SI", 2)
    assert stocks["ts_code"].tolist() == ["600010.SH", "000002.SZ"]
    assert stocks["return_pct"].tolist() == pytest.approx([-30.0, -20.0])


def test_corporate_action_factor_jump_increases_shares_and_adjusts_cost(monkeypatch):
    rows = [
        bar_row("300533.SZ", D1, previous=10, open_price=10, high=10, low=10, close=10, factor=1.0),
        bar_row("300533.SZ", D2, previous=6.67, open_price=6.7, high=6.8, low=6.6, close=6.75, factor=1.5),
    ]
    runtime = build_runtime(monkeypatch, rows, name="冰川网络")
    at_open(runtime, D1)
    bought = runtime._order("300533.SZ", 1000)
    assert bought is not None and bought.filled == 1000
    runtime.portfolio.new_day()
    runtime.current_day = D2
    runtime._apply_corporate_actions(D2)
    position = runtime.portfolio.positions["300533.SZ"]
    assert position.amount == 1500 and position.closeable_amount == 1500
    assert position.avg_cost == pytest.approx(10005 / 1500)
    assert runtime.portfolio.cash == pytest.approx(89995.0)
    assert runtime.corporate_actions[0]["factor_ratio"] == pytest.approx(1.5)
    runtime.phase = "open"
    runtime._mark_positions("open")
    assert position.value == pytest.approx(1500 * 6.7)


def test_canslim_snapshot_uses_previous_completed_day_and_returns_market_regime(monkeypatch):
    d0 = date(2026, 1, 2)
    rows = [
        bar_row("600000.SH", d0, previous=10, open_price=10, high=10, low=10, close=10),
        bar_row("600000.SH", D1, previous=10, open_price=10, high=10, low=10, close=10),
    ]
    captured: dict = {}

    class FakeCanslimService:
        def __init__(self, _session):
            pass

        def screen(self, **kwargs):
            captured.update(kwargs)
            return {
                "stocks": [{"ts_code": "600000.SH", "name": "浦发银行", "score": 7, "details": {"RPS": 88.0}}],
                "meta": {"market_ok": True, "market_state": "正常", "top_sectors": ["银行"]},
            }

    monkeypatch.setattr(module, "CanslimScreeningService", FakeCanslimService)
    runtime = build_runtime(monkeypatch, rows)
    runtime.current_day = D1
    runtime.current_dt = datetime.combine(D1, dt_time(9, 30))
    runtime.phase = "open"
    snapshot = runtime._get_canslim_snapshot(min_score=5)
    assert captured["trade_date"] == d0 and captured["min_score"] == 5
    assert snapshot["market_ok"] is True and snapshot["market_state"] == "正常"
    assert snapshot["stocks"].iloc[0]["ts_code"] == "600000.SH"
    assert snapshot["stocks"].iloc[0]["score"] == 7
