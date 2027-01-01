"""Shared equal-weight industry return aggregation for CANSLIM G and backtests."""
from __future__ import annotations

from collections.abc import Mapping


def equal_weight_industry_returns(
    stock_returns: Mapping[str, float],
    industry_by_code: Mapping[str, str],
) -> dict[str, float]:
    """Average stock returns inside each industry using the current Tushare industry map."""
    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    for code, value in stock_returns.items():
        industry = industry_by_code.get(code)
        if not industry:
            continue
        totals[industry] = totals.get(industry, 0.0) + float(value)
        counts[industry] = counts.get(industry, 0) + 1
    return {industry: totals[industry] / counts[industry] for industry in totals}


def rank_industries(industry_returns: Mapping[str, float], *, ascending: bool = False) -> list[tuple[str, float]]:
    """Return deterministic industry rankings for strength or decline selection."""
    return sorted(industry_returns.items(), key=lambda item: (item[1], item[0]), reverse=not ascending)
