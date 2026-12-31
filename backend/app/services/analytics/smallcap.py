"""Pure small-cap factor calculations. No I/O, database, network, or clock access."""
from __future__ import annotations

from typing import Any

from app.services.analytics.indicators import calculate_wufu_momentum, gugu_angle, percentile_rank_scores

DEFAULTS = {
    "mv_min": 10.0, "mv_max": 100.0, "price_max": 10.0, "revenue_min": 1.0,
    "max_fetch": 600, "exclude_st": True, "min_list_days": 365, "min_bars_ratio": 0.9,
}

EMPTY_FACTORS: dict[str, Any] = {
    "f1_momentum": None, "f1_annualized": None, "f1_r2": None,
    "a5": None, "a20": None, "f2_slope_diff": None,
    "score1": None, "score2": None, "score": None, "bars": 0,
}


def estimate_deducted_net_profit(raw: dict[str, Any]) -> float | None:
    """Legacy approximation retained for threshold screening, in CNY."""
    def value(key: str) -> float:
        item = raw.get(key)
        return float(item) if item not in (None, "") else 0.0
    try:
        operating_profit = value("operate_profit")
        non_operating_income = value("non_oper_income")
        non_operating_expense = value("non_oper_exp")
        income_tax = value("income_tax")
        total_profit = value("total_profit")
        pre_tax = operating_profit - non_operating_income + non_operating_expense
        rate = income_tax / total_profit if total_profit > 0 else 0.25
        if not 0 <= rate <= 1:
            rate = 0.25
        return pre_tax * (1 - rate)
    except (TypeError, ValueError):
        return None


def passes_financial_filter(revenue_cny: float | None, net_income_cny: float | None, deducted_cny: float | None, revenue_min_yi: float) -> bool:
    revenue = (revenue_cny or 0.0) / 1e8
    net_income = (net_income_cny or 0.0) / 1e8
    deducted = (deducted_cny or 0.0) / 1e8
    return net_income > 0 and revenue > revenue_min_yi and deducted > 0


def attach_factor_scores(rows: list[dict[str, Any]], closes_by_code: dict[str, list[float]], min_bars_ratio: float = 0.9, expected_window: int | None = None) -> None:
    """Attach momentum/angle factors and cross-sectional percentile scores in place."""
    window = expected_window if expected_window is not None else max((len(values) for values in closes_by_code.values()), default=0)
    min_bars = int(window * min_bars_ratio)
    first_raw: list[float | None] = []
    second_raw: list[float | None] = []
    for row in rows:
        closes = closes_by_code.get(row["ts_code"], [])
        count = len(closes)
        if count < min_bars or window < 23:
            row.update(EMPTY_FACTORS)
            row["bars"] = count
            first_raw.append(None); second_raw.append(None)
            continue
        momentum = calculate_wufu_momentum(closes, lookback=20)
        a5 = gugu_angle(closes, 5)
        a20 = gugu_angle(closes, 20)
        row["f1_momentum"] = round(momentum["momentum"], 6) if momentum else None
        row["f1_annualized"] = round(momentum["annualized"] * 100, 2) if momentum else None
        row["f1_r2"] = round(momentum["r2"], 4) if momentum else None
        row["a5"] = round(a5, 2) if a5 is not None else None
        row["a20"] = round(a20, 2) if a20 is not None else None
        row["f2_slope_diff"] = round(a20 - a5, 2) if a5 is not None and a20 is not None else None
        row["bars"] = count
        first_raw.append(row["f1_momentum"])
        second_raw.append(row["f2_slope_diff"])
    for row, score1, score2 in zip(rows, percentile_rank_scores(first_raw), percentile_rank_scores(second_raw)):
        row["score1"] = score1
        row["score2"] = score2
        row["score"] = round(score1 * 0.5 + score2 * 0.5, 1) if score1 is not None and score2 is not None else None
