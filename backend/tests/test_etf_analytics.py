from __future__ import annotations

import numpy as np

from app.services.analytics.etf import KLINE_LIMIT, adjust_split, calculate_etf_card, moving_average


def test_moving_average_has_warmup_and_four_decimal_rounding():
    assert moving_average([1, 2, 3, 4], 3) == [None, None, 2.0, 3.0]
    result = moving_average([1.11111] * 5, 3)
    assert result[:2] == [None, None]
    assert result[2:] == [1.1111, 1.1111, 1.1111]
    assert moving_average([1, 2], 5) == [None, None]


def test_adjust_split_preserves_legacy_conversion_boundary_rule():
    assert adjust_split([2.0, 2.5]).tolist() == [2.0, 2.5]  # exactly 25% is not adjusted
    adjusted = adjust_split([2.0, 2.0, 2.6])
    assert np.allclose(adjusted, [2.0 / 1.3, 2.0 / 1.3, 2.6])


def test_etf_card_preserves_frontend_contract_and_analytics():
    n = 100
    dates = [f"2026{i:04d}" for i in range(n)]
    closes = np.arange(1, n + 1, dtype=float)
    card = calculate_etf_card(
        "518880.SH", "黄金ETF", "大宗商品", "贵金属", dates,
        closes * 0.99, closes * 1.01, closes * 0.98, closes,
    )
    assert card is not None
    assert {"code", "name", "attr", "industry", "price", "change_pct", "gain_5d", "gain_10d", "gain_20d", "latest_date", "slope", "dates", "open", "high", "low", "close", "ma1", "ma5", "ma10", "ma20"} == set(card)
    assert card["code"] == "518880" and card["latest_date"] == "20260099"
    assert card["price"] == 100.0
    assert card["change_pct"] == 1.01
    assert card["gain_5d"] == 5.26
    assert card["gain_10d"] == 11.11
    assert card["gain_20d"] == 25.0
    assert len(card["dates"]) == len(card["close"]) == KLINE_LIMIT
    assert card["ma5"][:4] == [None] * 4 and card["ma5"][4] == 13.0
    assert set(card["slope"]) == {"a5", "a10", "a20", "a30"}
    assert all(len(series) == KLINE_LIMIT for series in card["slope"].values())
    assert card["slope"]["a30"][-1] is not None


def test_etf_card_rejects_mismatched_arrays():
    try:
        calculate_etf_card("518880.SH", "黄金ETF", "大宗商品", "贵金属", ["20261230"], [1], [1], [1], [])
    except ValueError as exc:
        assert "equal lengths" in str(exc)
    else:
        raise AssertionError("mismatched OHLCV lengths must fail")
