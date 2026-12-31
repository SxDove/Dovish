import numpy as np
from app.services.analytics import technical
from app.services.analytics.trend import chart_analysis, micro_analysis


def test_technical_indicators_are_pure_and_bounded():
    close = np.linspace(10, 20, 80)
    high, low, volume = close * 1.01, close * 0.99, np.linspace(1000, 2000, 80)
    # Preserve legacy formula exactly: its three sub-scores can peak above nominal 40.
    assert 0 <= technical.trend_strength(close) <= 65
    rsi = technical.rsi_series(close)
    assert len(rsi) == len(close) and rsi[-1] > 90
    smooth = technical.ema(close, 12)
    assert len(smooth) == len(close) and smooth[-1] > smooth[0]
    assert technical.atr(high, low, close, 14) > 0
    score, coefficient = technical.volatility_adjust(high, low, close)
    assert score in {5, 10, 15, 20} and coefficient > 0
    assert technical.market_micro(volume) in {2, 3, 5, 8, 10}
    assert technical.is_capital_flight(close, volume) is False


def test_chart_and_micro_analytics_have_frontend_contract():
    n = 80
    dates = [f"2026{i:04d}" for i in range(n)]
    close = 10 + np.sin(np.arange(n) / 5) + np.arange(n) * 0.02
    open_ = close * 0.995
    high, low, volume = close * 1.02, close * 0.98, np.linspace(1000, 2500, n)
    chart = chart_analysis(dates, open_, high, low, close, volume)
    assert len(chart["dates"]) == n and len(chart["ma60"]) == n
    assert {"ma5", "ma10", "ma20", "ma1", "ma60", "rsi", "macd", "kdj", "slope", "atr14"} <= set(chart)
    micro = micro_analysis(open_, high, low, close, volume)
    assert {"shakeout", "combos", "a20_peak10"} == set(micro)
    assert len(micro["combos"]["results"]) == 6
