import numpy as np
from app.services.analytics import technical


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
