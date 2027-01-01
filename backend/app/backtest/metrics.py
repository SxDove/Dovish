"""Pure deterministic performance metrics for daily equity curves."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
import math

import numpy as np

TRADING_DAYS = 252


def _round(value: float | None, digits: int = 4) -> float | None:
    return None if value is None or not math.isfinite(value) else round(float(value), digits)


def daily_returns(equity: Sequence[float]) -> np.ndarray:
    values = np.asarray(equity, dtype=float)
    if len(values) < 2:
        return np.array([], dtype=float)
    previous = values[:-1]
    return np.divide(values[1:] - previous, previous, out=np.zeros_like(previous), where=previous > 0)


def max_drawdown(equity: Sequence[float]) -> tuple[float, int]:
    """Return max drawdown magnitude in [0,1] and its longest underwater span in observations."""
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


def performance_metrics(
    equity: Sequence[float],
    dates: Sequence[date] | None = None,
    *,
    risk_free_rate: float = 0.0,
) -> dict:
    """Compute return/risk statistics; percentage fields are stored as percentage points."""
    values = np.asarray(equity, dtype=float)
    if len(values) == 0:
        raise ValueError("equity curve is empty")
    first, last = float(values[0]), float(values[-1])
    returns = daily_returns(values)
    periods = len(returns)
    cumulative = last / first - 1.0 if first > 0 else None
    annualized = ((last / first) ** (TRADING_DAYS / periods) - 1.0) if periods > 0 and first > 0 and last > 0 else None
    volatility = float(np.std(returns, ddof=1)) if len(returns) > 1 else 0.0
    drawdown, underwater_days = max_drawdown(values)
    rf_daily = (1.0 + risk_free_rate) ** (1.0 / TRADING_DAYS) - 1.0
    excess = returns - rf_daily
    sharpe = float(np.mean(excess) / volatility * math.sqrt(TRADING_DAYS)) if volatility > 0 else None
    downside = np.minimum(excess, 0.0)
    downside_deviation = float(math.sqrt(float(np.mean(downside ** 2)))) if len(downside) else 0.0
    sortino = float(np.mean(excess) / downside_deviation * math.sqrt(TRADING_DAYS)) if downside_deviation > 0 else None
    calmar = float(annualized / drawdown) if annualized is not None and drawdown > 0 else None
    weekly = weekly_return_series(dates, values) if dates is not None else []
    return {
        "observations": len(values),
        "cumulative_return_pct": _round(cumulative * 100 if cumulative is not None else None),
        "annualized_return_pct": _round(annualized * 100 if annualized is not None else None),
        "annualized_volatility_pct": _round(volatility * math.sqrt(TRADING_DAYS) * 100),
        "max_drawdown_pct": _round(drawdown * 100),
        "max_drawdown_underwater_observations": underwater_days,
        "sharpe_ratio": _round(sharpe),
        "sortino_ratio": _round(sortino),
        "calmar_ratio": _round(calmar),
        "weekly_win_rate_pct": _round(sum(item > 0 for item in weekly) / len(weekly) * 100) if weekly else None,
        "best_week_return_pct": _round(max(weekly) * 100) if weekly else None,
        "worst_week_return_pct": _round(min(weekly) * 100) if weekly else None,
        "weekly_observations": len(weekly),
    }
