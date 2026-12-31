"""Pure deterministic market indicators shared by services and legacy adapters."""
from __future__ import annotations

import math
import numpy as np

RAD = 57.2958


def calculate_wufu_momentum(closes: list[float], lookback: int = 20) -> dict[str, float] | None:
    """Weighted log-price trend momentum used by the Wufu factor."""
    n = lookback + 1
    if len(closes) < n:
        return None
    series = [float(c) for c in closes[-n:]]
    if any(c <= 0 for c in series):
        return None
    y = np.log(np.array(series, dtype=float))
    x = np.arange(len(y), dtype=float)
    weights = np.linspace(1, 2, len(y))
    w = weights ** 2
    w_sum = w.sum()
    x_bar = float((w * x).sum() / w_sum)
    y_bar = float((w * y).sum() / w_sum)
    dx, dy = x - x_bar, y - y_bar
    variance_x = float((w * dx ** 2).sum())
    if variance_x == 0:
        return {"slope": 0.0, "annualized": 0.0, "r2": 0.0, "momentum": 0.0}
    slope = float((w * dx * dy).sum() / variance_x)
    intercept = y_bar - slope * x_bar
    annualized = math.exp(slope * 250) - 1
    predicted = slope * x + intercept
    ss_res = float((weights * (y - predicted) ** 2).sum())
    ss_tot = float((weights * (y - y.mean()) ** 2).sum())
    r2 = 1 - ss_res / ss_tot if ss_tot else 0.0
    return {"slope": slope, "annualized": annualized, "r2": r2, "momentum": annualized * r2}


def gugu_angle(closes: list[float], n: int) -> float | None:
    """Latest two-day smoothed angle of the n-day moving average, in degrees."""
    if len(closes) < n + 3:
        return None
    angles = []
    try:
        for end in (len(closes), len(closes) - 1):
            ma_now = float(np.mean(closes[end - n:end]))
            ma_prev = float(np.mean(closes[end - n - 1:end - 1]))
            k = math.log(ma_now / ma_prev) if ma_prev > 0 else 0.0
            angles.append(math.atan(k * 100) * RAD)
    except (ValueError, ZeroDivisionError):
        return None
    return (angles[0] + angles[1]) / 2.0


def gugu_angle_series(closes, n: int) -> list[float | None]:
    """Smoothed moving-average angle for every bar; warm-up values are None."""
    m = len(closes)
    out = [None] * m
    if m < n + 3:
        return out
    ma = np.full(m, np.nan)
    for i in range(n - 1, m):
        ma[i] = float(np.mean(closes[i - n + 1:i + 1]))
    ang = np.full(m, np.nan)
    for i in range(n, m):
        if ma[i - 1] > 0 and not np.isnan(ma[i]) and not np.isnan(ma[i - 1]):
            ang[i] = np.arctan(np.log(ma[i] / ma[i - 1]) * 100) * RAD
    for i in range(n + 1, m):
        if not np.isnan(ang[i]) and not np.isnan(ang[i - 1]):
            out[i] = round(float((ang[i] + ang[i - 1]) / 2.0), 3)
    return out


def percentile_rank_scores(values: list[float | None]) -> list[float | None]:
    """Convert raw factor values to 0..100 cross-sectional ranks; ties share rank."""
    indices = [i for i, value in enumerate(values) if value is not None]
    if not indices:
        return [None] * len(values)
    ordered = sorted(indices, key=lambda i: values[i])
    count = len(ordered)
    result: list[float | None] = [None] * len(values)
    i = 0
    while i < count:
        j = i
        while j + 1 < count and values[ordered[j + 1]] == values[ordered[i]]:
            j += 1
        score = round(((i + j) / 2.0) / max(count - 1, 1) * 100, 1)
        for k in range(i, j + 1):
            result[ordered[k]] = score
        i = j + 1
    return result
