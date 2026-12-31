from app.services.analytics.smallcap import attach_factor_scores, estimate_deducted_net_profit, passes_financial_filter


def test_deducted_profit_and_financial_thresholds():
    raw = {"operate_profit": 100.0, "non_oper_income": 10.0, "non_oper_exp": 2.0, "income_tax": 20.0, "total_profit": 100.0}
    assert abs(estimate_deducted_net_profit(raw) - 73.6) < 1e-9
    assert passes_financial_filter(200_000_000, 10_000_000, 8_000_000, 1.0)
    assert not passes_financial_filter(80_000_000, 10_000_000, 8_000_000, 1.0)
    assert not passes_financial_filter(200_000_000, -1, 8_000_000, 1.0)


def test_attach_factor_scores_is_cross_sectional_and_requires_complete_bars():
    rows = [{"ts_code": "A"}, {"ts_code": "B"}, {"ts_code": "C"}]
    rising = [float(i + 1) for i in range(26)]
    flat = [10.0] * 26
    closes = {"A": rising, "B": flat, "C": rising[:10]}
    attach_factor_scores(rows, closes, min_bars_ratio=0.9, expected_window=26)
    assert rows[0]["bars"] == 26 and rows[1]["bars"] == 26 and rows[2]["bars"] == 10
    assert rows[0]["f1_momentum"] is not None and rows[0]["f2_slope_diff"] is not None
    assert rows[2]["score"] is None
    scored = [row["score"] for row in rows[:2]]
    assert scored[0] == 100.0 and scored[1] == 0.0
