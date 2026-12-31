from datetime import date
from app.services.analytics.canslim import calculate_25day_momentum, calculate_annual_net_income_cagr, calculate_latest_quarter_profit_qoq, score_canslim


def test_cagr_uses_available_three_annual_points():
    result = calculate_annual_net_income_cagr([100.0, 120.0, 144.0])
    assert result["years"] == 2
    assert abs(result["value_pct"] - 20.0) < 1e-9
    assert calculate_annual_net_income_cagr([100.0])["value_pct"] is None
    assert calculate_annual_net_income_cagr([-1.0, 10.0])["value_pct"] is None


def test_momentum_and_score_contract():
    closes = [10.0 * (1.001 ** i) for i in range(30)]
    momentum = calculate_25day_momentum(closes)
    assert momentum["score"] > 0
    fin = {"np_cut_yoy": 30.0, "roe": 18.0, "avg_growth_5yr": 21.0, "cagr_years": 2}
    chart = {"near_high_ratio": 0.9, "gain_from_low": 0.4, "momentum_score": momentum["score"], "momentum_annualized": momentum["annualized"], "momentum_r2": momentum["r_squared"]}
    score, details = score_canslim("000001", "测试", 100e8, 2.0, 90, {"ok": True, "state": "正常", "count": 4}, fin, chart, industry="银行", top_sectors={"银行"}, sector_rps=90, sector_rank=1, sector_count=10)
    assert score == 8 and details["A"]["cagr_years"] == 2
    assert all(details[key]["pass"] for key in "CANSLIM G".replace(" ", ""))


def test_c_dimension_compares_latest_quarter_with_previous_quarter():
    # Q2 single = 220-100 = 120; Q3 single = 390-220 = 170; QoQ = +41.67%.
    result = calculate_latest_quarter_profit_qoq([(date(2026, 3, 31), 100.0), (date(2026, 6, 30), 220.0), (date(2026, 9, 30), 390.0)])
    assert result["latest_end_date"] == "2026-09-30" and result["previous_end_date"] == "2026-06-30"
    assert result["latest_single_quarter_cny"] == 170.0 and result["previous_single_quarter_cny"] == 120.0
    assert abs(result["value_pct"] - 41.67) < 1e-9
    fin = {"profit_qoq_pct": 41.67, "roe": 18.0, "avg_growth_5yr": 21.0, **result}
    score, details = score_canslim("x", "x", 100e8, 1, 90, {"ok": True, "total": 1}, fin, {"near_high_ratio": .9, "gain_from_low": .1, "momentum_score": .3})
    assert details["C"]["pass"] and "上一季报" in details["C"]["desc"] and score == 6
