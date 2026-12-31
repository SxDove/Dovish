"""Pure ETF card calculations migrated from the legacy sector overview."""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from app.services.analytics.indicators import gugu_angle_series

# 份额折算脏点阈值：ETF 单日涨跌上限 ±10%（QDII 跨境可更大），>25% 必为折算。
SPLIT_RET_THRESHOLD = 0.25
# 返回最近 K 线根数（60 根展示 + 均线预热余量）。
KLINE_LIMIT = 90


def moving_average(values: Sequence[float], period: int) -> list[float | None]:
    """Simple moving average with front padding and four-decimal rounding."""
    data = np.asarray(values, dtype=float)
    n = len(data)
    if n < period:
        return [None] * n
    result = np.convolve(data, np.ones(period) / period, mode="valid")
    pad = [None] * (n - len(result))
    return pad + [round(float(value), 4) for value in result]


def adjust_split(closes: Sequence[float]) -> np.ndarray:
    """Apply the legacy close-to-close forward-adjustment rule for share conversions.

    Any adjacent return above 25% in absolute value is treated as a conversion
    boundary, and all earlier closes are divided by that boundary's raw ratio.
    This intentionally preserves the calculation used by the existing page.
    """
    adjusted = np.asarray(closes, dtype=float).copy()
    for index in range(len(adjusted) - 1, 0, -1):
        previous = adjusted[index - 1]
        if previous > 0 and abs(adjusted[index] / previous - 1) > SPLIT_RET_THRESHOLD:
            factor = adjusted[index] / previous
            adjusted[:index] = adjusted[:index] / factor
    return adjusted


def calculate_etf_card(
    ts_code: str,
    name: str,
    attr: str,
    industry: str,
    dates: Sequence[str],
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
) -> dict | None:
    """Build one card with adjusted OHLC, MA1/5/10/20, returns and angle slopes."""
    if not (len(dates) == len(opens) == len(highs) == len(lows) == len(closes)):
        raise ValueError("ETF OHLCV arrays must have equal lengths")
    if len(closes) == 0:
        return None

    op = np.asarray(opens, dtype=float)
    hi = np.asarray(highs, dtype=float)
    lo = np.asarray(lows, dtype=float)
    raw_close = np.asarray(closes, dtype=float)
    adjusted_close = adjust_split(raw_close)

    # 保持旧接口的 OHLC 前复权口径：先算比例，再把开盘/最高/最低同步缩放。
    factor_series = raw_close / adjusted_close
    op = op / factor_series
    hi = hi / factor_series
    lo = lo / factor_series
    cl = adjusted_close

    start = max(0, len(cl) - KLINE_LIMIT)
    card_dates = list(dates[start:])
    op, hi, lo, cl = op[start:], hi[start:], lo[start:], cl[start:]

    def _return(days: int) -> float | None:
        if len(cl) > days and cl[-1 - days] > 0:
            return round(float(cl[-1] / cl[-1 - days] - 1) * 100, 2)
        return None

    change_pct = None
    if len(cl) >= 2:
        change_pct = round(float(cl[-1] / cl[-2] - 1) * 100, 2)

    return {
        "code": ts_code.split(".")[0],
        "name": name,
        "attr": attr,
        "industry": industry,
        "price": round(float(cl[-1]), 3),
        "change_pct": change_pct,
        "gain_5d": _return(5),
        "gain_10d": _return(10),
        "gain_20d": _return(20),
        "latest_date": card_dates[-1] if card_dates else "",
        "slope": {f"a{period}": gugu_angle_series(cl, period) for period in (5, 10, 20, 30)},
        "dates": card_dates,
        "open": [round(float(value), 4) for value in op],
        "high": [round(float(value), 4) for value in hi],
        "low": [round(float(value), 4) for value in lo],
        "close": [round(float(value), 4) for value in cl],
        "ma1": moving_average(cl, 1),
        "ma5": moving_average(cl, 5),
        "ma10": moving_average(cl, 10),
        "ma20": moving_average(cl, 20),
    }
