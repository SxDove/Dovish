from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from app.backtest.contracts import BacktestRequest
from app.backtest.metrics import performance_metrics, weekly_return_series
from app.backtest.script_runtime import StrategyExecutionError, nth_period_dates, validate_strategy_ast
from app.services.analytics.sector import equal_weight_industry_returns, rank_industries


def test_equal_weight_industry_returns_and_deterministic_ranking():
    returns = {"A": 0.10, "B": -0.10, "C": -0.05, "D": 0.02}
    industries = {"A": "银行", "B": "银行", "C": "煤炭", "D": "煤炭"}
    aggregated = equal_weight_industry_returns(returns, industries)
    assert aggregated["银行"] == 0.0
    assert aggregated["煤炭"] == pytest.approx(-0.015)
    ranked = rank_industries(aggregated, ascending=True)
    assert [item[0] for item in ranked] == ["煤炭", "银行"]
    assert ranked[0][1] == pytest.approx(-0.015) and ranked[1][1] == 0.0
    assert equal_weight_industry_returns({"X": 0.2}, industries) == {}


def test_metrics_known_equity_sequence_and_drawdown():
    metrics = performance_metrics([100.0, 110.0, 99.0, 120.0])
    assert metrics["cumulative_return_pct"] == 20.0
    assert metrics["max_drawdown_pct"] == 10.0
    assert metrics["max_drawdown_underwater_observations"] == 1
    assert metrics["observations"] == 4


def test_weekly_returns_win_rate_and_flat_curve_guards():
    dates = [date(2026, 1, 5), date(2026, 1, 12), date(2026, 1, 19), date(2026, 1, 26)]
    weekly = weekly_return_series(dates, [100.0, 102.0, 101.0, 105.0])
    assert len(weekly) == 3 and weekly[0] > 0 and weekly[1] < 0 and weekly[2] > 0
    metrics = performance_metrics([100.0, 102.0, 101.0, 105.0], dates)
    assert metrics["weekly_win_rate_pct"] == 66.6667
    flat = performance_metrics([100.0, 100.0, 100.0])
    assert flat["max_drawdown_pct"] == 0.0 and flat["sharpe_ratio"] is None and flat["sortino_ratio"] is None


def test_backtest_request_requires_explicit_stock_scope():
    with pytest.raises(ValidationError):
        BacktestRequest(n=60, m=2, p=3, start_date=date(2026, 1, 1), end_date=date(2026, 12, 1))
    request = BacktestRequest(n=60, m=2, p=3, stock_scope="per_industry", start_date=date(2026, 1, 1), end_date=date(2026, 12, 1))
    assert request.stock_scope == "per_industry"


def test_strategy_ast_sandbox_allows_functions_and_rejects_escape_surfaces():
    tree = validate_strategy_ast("def initialize(context):\n    run_weekly(rebalance, weekday=1, time='open')\n")
    assert isinstance(tree, object)
    for code in (
        "import os\ndef initialize(context):\n    pass",
        "def initialize(context):\n    while True:\n        pass",
        "def initialize(context):\n    x = ().__class__",
    ):
        with pytest.raises(StrategyExecutionError):
            validate_strategy_ast(code)


def test_joinquant_style_weekly_monthly_ordinals_clamp_and_count_from_end():
    days = [date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7), date(2026, 2, 2), date(2026, 2, 3)]
    assert nth_period_dates(days, "week", 1) == {date(2026, 1, 5), date(2026, 2, 2)}
    assert nth_period_dates(days, "week", -1) == {date(2026, 1, 7), date(2026, 2, 3)}
    assert nth_period_dates(days, "month", 1) == {date(2026, 1, 5), date(2026, 2, 2)}
    assert nth_period_dates(days, "month", 10) == {date(2026, 1, 7), date(2026, 2, 3)}
