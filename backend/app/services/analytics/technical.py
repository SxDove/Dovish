"""Pure technical indicators and market-position scoring; no I/O."""
from __future__ import annotations

import numpy as np


def trend_strength(close) -> int:
    if len(close) < 60:
        return 20
    ma3, ma10, ma20, ma60 = (float(np.mean(close[-n:])) for n in (3, 10, 20, 60))
    current = float(close[-1])
    bull = 30 if ma3 > ma10 > ma20 > ma60 else 20 if ma3 > ma10 > ma20 else 10 if ma10 > ma20 else 0
    ma20_prev = float(np.mean(close[-25:-5]))
    slope = (ma20 - ma20_prev) / ma20_prev * 100 if ma20_prev > 0 else 0
    slope_score = max(0, min(20, (slope + 2) * 5))
    bias = (current - ma20) / ma20 * 100
    bias_score = max(0, 15 - (bias - 5) * 3) if bias > 5 else min(20, abs(bias) * 2) if bias < -5 else 15
    return int(bull + slope_score + bias_score)


def rsi_series(close, window: int = 14):
    diff = np.diff(close)
    gains, losses = np.where(diff > 0, diff, 0), np.where(diff < 0, -diff, 0)
    avg_gain, avg_loss = np.zeros_like(close), np.zeros_like(close)
    if len(close) > window:
        avg_gain[window], avg_loss[window] = float(np.mean(gains[:window])), float(np.mean(losses[:window]))
        for i in range(window + 1, len(close)):
            avg_gain[i] = (avg_gain[i - 1] * (window - 1) + gains[i - 1]) / window
            avg_loss[i] = (avg_loss[i - 1] * (window - 1) + losses[i - 1]) / window
    rs = avg_gain / (avg_loss + 1e-8)
    return 100 - 100 / (1 + rs)


def ema(series, period: int):
    result = np.zeros_like(series)
    result[0] = series[0]
    multiplier = 2.0 / (period + 1)
    for i in range(1, len(series)):
        result[i] = (series[i] - result[i - 1]) * multiplier + result[i - 1]
    return result


def momentum_fatigue(close, volume) -> int:
    if len(close) < 30:
        return 15
    penalty = 20 if close[-1] >= np.max(close[-10:]) * 0.998 and np.mean(volume[-5:]) < np.mean(volume[-10:-5]) * 0.85 else 0
    rsi = rsi_series(close)
    if len(rsi) >= 5 and not np.isnan(rsi[-1]) and not np.isnan(rsi[-5]) and close[-1] > close[-5] and rsi[-1] < rsi[-5] * 0.98:
        penalty += 15
    macd = ema(close, 12) - ema(close, 26)
    hist = macd - ema(macd, 9)
    if len(hist) >= 4 and 0 < hist[-1] < hist[-2] < hist[-3]:
        penalty += 10
    return int(max(0, 30 - penalty))


def true_range(high, low, close):
    tr = np.zeros_like(close)
    tr[0] = high[0] - low[0]
    for i in range(1, len(close)):
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
    return tr


def atr(high, low, close, period: int = 14) -> float:
    tr = true_range(high, low, close)
    result = np.full_like(close, np.nan)
    result[:period] = np.mean(tr[:period])
    for i in range(period, len(close)):
        result[i] = (result[i - 1] * (period - 1) + tr[i]) / period
    return float(result[-1]) if not np.isnan(result[-1]) else 0.0


def volatility_adjust(high, low, close):
    if len(close) < 60:
        return 10, 1.0
    atr14, atr60 = atr(high, low, close, 14), atr(high, low, close, 60)
    ratio = atr14 / atr60 if atr60 > 0 else 1.0
    if ratio < 0.8: return 20, 1.0
    if ratio > 1.5: return 5, 0.5
    if ratio > 1.2: return 10, 0.75
    return 15, 1.0


def market_micro(volume) -> int:
    if len(volume) < 5 or np.all(volume == 0):
        return 5
    ratio = volume[-1] / np.mean(volume[-5:])
    if ratio > 1.5: return 2
    if ratio > 1.2: return 10
    if ratio < 0.7: return 3
    return 8


def is_capital_flight(close, volume) -> bool:
    if len(close) < 4:
        return False
    return sum(1 for i in range(-3, 0) if close[i] < close[i - 1] and volume[i] > volume[i - 1] * 1.1) >= 2
