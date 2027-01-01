"""Pure deterministic performance metrics for daily equity curves.

The wording and formulas intentionally follow the local "joinquant_pilot"
reference: 250 trading days per year, initial capital is day zero, Sharpe uses
sample standard deviation (ddof=1), and turnover is single-sided.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
import math

import numpy as np

TRADING_DAYS = 250


def _round(value: float | None, digits: int = 4) -> float | None:
    return None if value is None or not math.isfinite(value) else round(float(value), digits)


def daily_returns(equity: Sequence[float]) -> np.ndarray:
    values = np.asarray(equity, dtype=float)
    if len(values) < 2:
        return np.array([], dtype=float)
    previous = values[:-1]
    return np.divide(values[1:] - previous, previous, out=np.zeros_like(previous), where=previous > 0)


def max_drawdown(equity: Sequence[float]) -> tuple[float, int]:
    """Return max drawdown magnitude in [0,1] and its longest underwater span."""
    values = np.asarray(equity, dtype=float)
    if len(values) == 0:
        return 0.0, 0
    peaks = np.maximum.accumulate(values)
    drawdowns = np.divide(values, peaks, out=np.ones_like(values), where=peaks > 0) - 1.0
    magnitude = float(max(0.0, -drawdowns.min()))
    longest = current = 0
    for drawdown in drawdowns:
        if drawdown < 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return magnitude, longest


def drawdown_span(equity: Sequence[float]) -> dict[str, int | None]:
    """Locate the peak-to-recovery span of the maximum drawdown.

    recovery_index is the first later observation that regains the old high.
    When the curve never recovers, the span ends at the last point, as in
    joinquant_pilot. Indices include a synthetic initial-capital point when
    the caller prepends one.
    """
    values = np.asarray(equity, dtype=float)
    if len(values) == 0:
        return {"peak_index": None, "trough_index": None, "recovery_index": None, "end_index": None, "duration": 0}
    peak_value = float(values[0])
    peak_index = 0
    worst = 0.0
    worst_peak = 0
    trough = 0
    for index, raw in enumerate(values):
        value = float(raw)
        if value > peak_value:
            peak_value, peak_index = value, index
        drawdown = value / peak_value - 1.0 if peak_value else 0.0
        if drawdown < worst:
            worst, worst_peak, trough = drawdown, peak_index, index
    recovery = next((index for index in range(trough + 1, len(values)) if values[index] >= values[worst_peak]), None)
    end_index = recovery if recovery is not None else len(values) - 1
    return {
        "peak_index": worst_peak,
        "trough_index": trough,
        "recovery_index": recovery,
        "end_index": end_index,
        "duration": max(0, end_index - worst_peak),
    }


def daily_return_stats(returns: Sequence[float]) -> dict[str, float | int | None]:
    """Daily win rate and profit/loss ratio, excluding flat observations."""
    values = np.asarray(returns, dtype=float)
    winning = values[values > 0]
    losing = values[values < 0]
    decided = len(winning) + len(losing)
    positive_mean = float(winning.mean()) if len(winning) else None
    negative_mean = float(-losing.mean()) if len(losing) else None
    return {
        "win_rate": len(winning) / decided if decided else None,
        "pl_ratio": positive_mean / negative_mean if positive_mean is not None and negative_mean else None,
        "avg_win_day": positive_mean,
        "avg_loss_day": negative_mean,
        "win_days": len(winning),
        "loss_days": len(losing),
        "flat_days": len(values) - decided,
    }


def weekly_return_series(dates: Sequence[date], equity: Sequence[float]) -> list[float]:
    """Resample daily equity to the last observation of each ISO week."""
    if len(dates) != len(equity):
        raise ValueError("dates and equity must have equal length")
    weekly: dict[tuple[int, int], float] = {}
    for day, value in zip(dates, equity):
        iso = day.isocalendar()
        weekly[(iso.year, iso.week)] = float(value)
    values = [weekly[key] for key in sorted(weekly)]
    return [values[index] / values[index - 1] - 1.0 for index in range(1, len(values)) if values[index - 1] > 0]


def benchmark_relative_metrics(
    strategy_equity: Sequence[float],
    benchmark_equity: Sequence[float],
    *,
    risk_free_rate: float = 0.04,
    annualization_days: int = TRADING_DAYS,
) -> dict[str, float | None]:
    """CAPM beta, annualised alpha and geometric cumulative excess return."""
    strategy = np.asarray(strategy_equity, dtype=float)
    benchmark = np.asarray(benchmark_equity, dtype=float)
    if len(strategy) != len(benchmark):
        raise ValueError("strategy_equity and benchmark_equity must have equal length")
    if len(strategy) < 2:
        return {"alpha": None, "beta": None, "excess_return": None, "benchmark_annual_return": None}
    strategy_returns = daily_returns(strategy)
    benchmark_returns = daily_returns(benchmark)
    periods = len(strategy_returns)
    strategy_total = float(strategy[-1] / strategy[0] - 1.0) if strategy[0] > 0 else None
    benchmark_total = float(benchmark[-1] / benchmark[0] - 1.0) if benchmark[0] > 0 else None
    strategy_annual = (
        (1.0 + strategy_total) ** (annualization_days / periods) - 1.0
        if strategy_total is not None and periods > 0 and 1.0 + strategy_total > 0 else None
    )
    benchmark_annual = (
        (1.0 + benchmark_total) ** (annualization_days / periods) - 1.0
        if benchmark_total is not None and periods > 0 and 1.0 + benchmark_total > 0 else None
    )
    beta = None
    if periods > 1:
        variance = float(np.var(benchmark_returns, ddof=1))
        if variance > 0:
            covariance = float(np.cov(strategy_returns, benchmark_returns, ddof=1)[0, 1])
            beta = covariance / variance
    alpha = (
        strategy_annual - (risk_free_rate + beta * (benchmark_annual - risk_free_rate))
        if strategy_annual is not None and benchmark_annual is not None and beta is not None else None
    )
    excess = (
        (1.0 + strategy_total) / (1.0 + benchmark_total) - 1.0
        if strategy_total is not None and benchmark_total is not None and 1.0 + benchmark_total > 0 else None
    )
    return {
        "alpha": alpha,
        "beta": beta,
        "excess_return": excess,
        "benchmark_annual_return": benchmark_annual,
    }


def performance_metrics(
    equity: Sequence[float],
    dates: Sequence[date] | None = None,
    *,
    risk_free_rate: float = 0.0,
    initial_equity: float | None = None,
    annualization_days: int = TRADING_DAYS,
    benchmark_equity: Sequence[float] | None = None,
) -> dict:
    """Compute return/risk statistics; percentage fields are percentage points.

    When initial_equity is supplied it becomes synthetic observation zero,
    so a loss on the first trading day is visible in return, volatility,
    Sharpe and max drawdown. observations still counts real trading days.
    """
    raw = np.asarray(equity, dtype=float)
    if len(raw) == 0:
        raise ValueError("equity curve is empty")
    values = np.concatenate(([float(initial_equity)], raw)) if initial_equity is not None else raw
    first, last = float(values[0]), float(values[-1])
    returns = daily_returns(values)
    periods = len(returns)
    cumulative = last / first - 1.0 if first > 0 else None
    annualized = ((last / first) ** (annualization_days / periods) - 1.0) if periods > 0 and first > 0 and last > 0 else None
    volatility = float(np.std(returns, ddof=1)) if len(returns) > 1 else 0.0
    drawdown, underwater_days = max_drawdown(values)
    span = drawdown_span(values)
    rf_daily = (1.0 + risk_free_rate) ** (1.0 / annualization_days) - 1.0
    excess = returns - rf_daily
    sharpe = float(np.mean(excess) / volatility * math.sqrt(annualization_days)) if volatility > 0 else None
    downside = np.minimum(excess, 0.0)
    downside_deviation = float(math.sqrt(float(np.mean(downside ** 2)))) if len(downside) else 0.0
    sortino = float(np.mean(excess) / downside_deviation * math.sqrt(annualization_days)) if downside_deviation > 0 else None
    calmar = float(annualized / drawdown) if annualized is not None and drawdown > 0 else None
    weekly = weekly_return_series(dates, raw) if dates is not None else []
    stats = daily_return_stats(returns)

    def source_index(index: int | None) -> int | None:
        if index is None:
            return None
        if initial_equity is None:
            return index
        return None if index == 0 else index - 1

    def date_at(index: int | None) -> str | None:
        source = source_index(index)
        return dates[source].isoformat() if dates is not None and source is not None and source < len(dates) else None

    result = {
        "observations": len(raw),
        "cumulative_return_pct": _round(cumulative * 100 if cumulative is not None else None),
        "annualized_return_pct": _round(annualized * 100 if annualized is not None else None),
        "annualized_volatility_pct": _round(volatility * math.sqrt(annualization_days) * 100),
        "max_drawdown_pct": _round(drawdown * 100),
        "max_drawdown_underwater_observations": underwater_days,
        "max_drawdown_duration_observations": span["duration"],
        "max_drawdown_start": date_at(span["peak_index"]),
        "max_drawdown_trough": date_at(span["trough_index"]),
        "max_drawdown_recover": date_at(span["recovery_index"]),
        "max_drawdown_recovered": span["recovery_index"] is not None if span["trough_index"] is not None else True,
        "sharpe_ratio": _round(sharpe),
        "sortino_ratio": _round(sortino),
        "calmar_ratio": _round(calmar),
        "daily_win_rate_pct": _round(stats["win_rate"] * 100 if stats["win_rate"] is not None else None),
        "daily_profit_loss_ratio": _round(stats["pl_ratio"]),
        "avg_win_day_pct": _round(stats["avg_win_day"] * 100 if stats["avg_win_day"] is not None else None),
        "avg_loss_day_pct": _round(stats["avg_loss_day"] * 100 if stats["avg_loss_day"] is not None else None),
        "win_days": stats["win_days"],
        "loss_days": stats["loss_days"],
        "flat_days": stats["flat_days"],
        "weekly_win_rate_pct": _round(sum(item > 0 for item in weekly) / len(weekly) * 100) if weekly else None,
        "best_week_return_pct": _round(max(weekly) * 100) if weekly else None,
        "worst_week_return_pct": _round(min(weekly) * 100) if weekly else None,
        "weekly_observations": len(weekly),
        "alpha_annual_pct": None,
        "beta": None,
        "geometric_excess_return_pct": None,
    }
    if benchmark_equity is not None and len(benchmark_equity) == len(raw):
        benchmark_values = (
            np.concatenate(([float(initial_equity)], np.asarray(benchmark_equity, dtype=float)))
            if initial_equity is not None else np.asarray(benchmark_equity, dtype=float)
        )
        relative = benchmark_relative_metrics(values, benchmark_values, annualization_days=annualization_days)
        result.update({
            "alpha_annual_pct": _round(relative["alpha"] * 100 if relative["alpha"] is not None else None),
            "beta": _round(relative["beta"]),
            "geometric_excess_return_pct": _round(relative["excess_return"] * 100 if relative["excess_return"] is not None else None),
        })
    return result
