"""Pure CANSLIM calculations over explicit inputs; no I/O or clock access."""
from __future__ import annotations

import math
from datetime import date
import numpy as np

C_GROWTH_MIN = 25.0
ROE_MIN = 17.0
AVG_GROWTH_MIN = 20.0
NEAR_HIGH_THRESHOLD = 0.85
MIN_MARKET_CAP = 50e8
MAX_MARKET_CAP = 500e8


def calculate_ibd_return(current: float, long_ago: float, mid_ago: float, short_ago: float) -> float | None:
    if min(current, long_ago, mid_ago, short_ago) <= 0:
        return None
    return round(((current / long_ago - 1) * 0.63 + (current / mid_ago - 1) * 0.21 + (current / short_ago - 1) * 0.16), 6)


def percentile_ranks(values: dict[str, float]) -> dict[str, float]:
    if not values:
        return {}
    if len(values) == 1:
        return {next(iter(values)): 50.0}
    ordered = sorted(values, key=lambda key: values[key])
    denominator = max(len(ordered) - 1, 1)
    return {key: round(index / denominator * 100, 1) for index, key in enumerate(ordered)}


def calculate_25day_momentum(close_prices) -> dict[str, float]:
    if close_prices is None or len(close_prices) < 25:
        return {"annualized": 0, "r_squared": 0, "score": 0}
    y = np.log(np.asarray(close_prices[-25:], dtype=float))
    x = np.arange(25)
    weights = np.linspace(1, 2, 25)
    w = weights ** 2
    w_sum = w.sum()
    x_bar = float((w * x).sum() / w_sum)
    y_bar = float((w * y).sum() / w_sum)
    dx, dy = x - x_bar, y - y_bar
    variance_x = float((w * dx ** 2).sum())
    if variance_x == 0:
        return {"annualized": 0, "r_squared": 0, "score": 0}
    slope = float((w * dx * dy).sum() / variance_x)
    intercept = y_bar - slope * x_bar
    annualized = math.exp(slope * 250) - 1
    predicted = slope * x + intercept
    ss_res = float((weights * (y - predicted) ** 2).sum())
    ss_tot = float((weights * (y - y.mean()) ** 2).sum())
    r2 = 1 - ss_res / ss_tot if ss_tot else 0.0
    return {"annualized": round(annualized * 100, 2), "r_squared": round(r2, 4), "score": round(annualized * r2, 4)}


def calculate_annual_net_income_cagr(values_ascending: list[float]) -> dict:
    """CAGR across the available annual points (database has at most three)."""
    values = [float(v) for v in values_ascending if v is not None]
    if len(values) < 2:
        return {"value_pct": None, "years": 0, "note": "年报数据不足"}
    earliest, latest = values[0], values[-1]
    years = len(values) - 1
    if earliest <= 0 or latest <= 0:
        return {"value_pct": None, "years": years, "note": "净利润为负"}
    cagr = (latest / earliest) ** (1.0 / years) - 1
    return {"value_pct": round(cagr * 100, 2), "years": years, "note": f"按{years}个年度增长区间计算"}


def calculate_latest_quarter_profit_qoq(cumulative_points: list[tuple]) -> dict:
    """Derive single-quarter attributable profit from cumulative reports and compare with prior quarter.

    ``cumulative_points`` contains ``(end_date, cumulative_profit_cny)``.
    Q1 is cumulative; Q2/Q3/Q4 subtract the immediately preceding cumulative report.
    """
    by_date = {}
    for end_date, value in sorted(cumulative_points):
        if value is not None and end_date not in by_date:
            by_date[end_date] = float(value)
    dates = sorted(by_date, reverse=True)
    if len(dates) < 2:
        return {"value_pct": None, "note": "季度利润表不足两期"}

    def single_quarter(end_date):
        month = end_date.month
        cumulative = by_date.get(end_date)
        if cumulative is None:
            return None
        if month == 3:
            return cumulative
        prior_day = {6: (3, 31), 9: (6, 30), 12: (9, 30)}.get(month)
        if prior_day is None:
            return None
        prior_date = date(end_date.year, prior_day[0], prior_day[1])
        prior = by_date.get(prior_date)
        return None if prior is None else cumulative - prior

    latest_date, previous_date = dates[0], dates[1]
    latest, previous = single_quarter(latest_date), single_quarter(previous_date)
    if latest is None or previous is None or previous == 0:
        return {"value_pct": None, "latest_end_date": latest_date.isoformat(), "previous_end_date": previous_date.isoformat(), "note": "累计利润不足或上季单季利润为0"}
    return {"value_pct": round((latest - previous) / abs(previous) * 100, 2), "latest_end_date": latest_date.isoformat(), "previous_end_date": previous_date.isoformat(), "latest_single_quarter_cny": round(latest, 2), "previous_single_quarter_cny": round(previous, 2), "note": "单季度归母净利润相对上一季报的环比增速"}


def score_canslim(code, name, circ_mv, turnover, rps, market_ok, fin, chart, industry="", top_sectors=None, sector_rps=50, sector_rank=0, sector_count=0):
    score = 0
    d = {}
    top_sectors = top_sectors or set()
    eps_growth = fin.get("profit_qoq_pct", fin.get("np_cut_yoy"))
    c_pass = eps_growth is not None and eps_growth >= C_GROWTH_MIN
    d["C"] = {"pass": c_pass, "value": f"{eps_growth:.2f}%" if eps_growth is not None else "暂无", "desc": "单季度归母净利润环比增速（相对上一季报）", "threshold": f"≥ {C_GROWTH_MIN}%", "detail": eps_growth, "profit_qoq_pct": eps_growth, **({"latest_end_date": fin.get("latest_end_date"), "previous_end_date": fin.get("previous_end_date"), "latest_single_quarter_cny": fin.get("latest_single_quarter_cny"), "previous_single_quarter_cny": fin.get("previous_single_quarter_cny")} if "latest_end_date" in fin else {})}
    score += int(c_pass)
    roe, avg_growth = fin.get("roe"), fin.get("avg_growth_5yr")
    a_pass = roe is not None and roe >= ROE_MIN and avg_growth is not None and avg_growth >= AVG_GROWTH_MIN
    d["A"] = {"pass": a_pass, "roe": f"{roe:.2f}%" if roe is not None else "暂无", "avg_growth_5yr": f"{avg_growth:.2f}%" if avg_growth is not None else "暂无", "cagr_years": fin.get("cagr_years", 0), "cagr_note": fin.get("cagr_note", ""), "desc": "ROE ≥ 17% 且可用年度净利润复合增速 ≥ 20%", "threshold": f"ROE≥{ROE_MIN}%, CAGR≥{AVG_GROWTH_MIN}%", "detail_roe": roe, "detail_avg5": avg_growth}
    score += int(a_pass)
    near_high = float(chart.get("near_high_ratio", 0))
    n_pass = near_high >= NEAR_HIGH_THRESHOLD
    d["N"] = {"pass": n_pass, "value": f"{near_high:.1%}", "desc": "接近新高" if n_pass else "远离高点", "near_high_ratio": round(near_high, 2), "gain_from_low": round(float(chart.get("gain_from_low", 0)), 4), "threshold": f"距52周高 ≤ {1-NEAR_HIGH_THRESHOLD:.0%}"}
    score += int(n_pass)
    s_pass = MIN_MARKET_CAP <= circ_mv <= MAX_MARKET_CAP
    d["S"] = {"pass": s_pass, "value": f"{circ_mv / 1e8:.1f}亿", "desc": "流通市值适中", "threshold": f"{MIN_MARKET_CAP / 1e8:.0f}亿 ~ {MAX_MARKET_CAP / 1e8:.0f}亿"}
    score += int(s_pass)
    l_pass = sector_rps >= 80
    d["L"] = {"pass": l_pass, "value": round(float(sector_rps), 1), "global_rps": round(float(rps), 1), "desc": "板块内RPS前20%龙头（前20%亮灯，前50%保留）", "threshold": "板块内前20%", "sector_rank": sector_rank, "sector_count": sector_count, "sector_name": industry}
    score += int(l_pass)
    momentum_score = chart.get("momentum_score", 0)
    i_pass = 0 < momentum_score <= 100
    d["I"] = {"pass": i_pass, "value": f"{momentum_score:.4f}", "desc": "25日动量（年化×R²，五福算法）", "threshold": "0 < 得分 ≤ 100", "momentum_annualized": chart.get("momentum_annualized", 0), "momentum_r2": chart.get("momentum_r2", 0), "momentum_score": momentum_score}
    score += int(i_pass)
    m_ok = market_ok.get("ok", False) if isinstance(market_ok, dict) else bool(market_ok)
    m_state = market_ok.get("state", "?") if isinstance(market_ok, dict) else ("正常" if market_ok else "走弱")
    m_count = market_ok.get("count", 0) if isinstance(market_ok, dict) else 0
    m_total = market_ok.get("total", 1) if isinstance(market_ok, dict) else 1
    m_name = market_ok.get("index_name", "全指等权") if isinstance(market_ok, dict) else "全指等权"
    d["M"] = {"pass": m_ok, "value": f"{'✅' if m_ok else '❌'} {m_state} ({m_count}/{m_total})", "index_code": market_ok.get("index_code", "932535.CSI") if isinstance(market_ok, dict) else "932535.CSI", "desc": f"{m_name} MA10法: {m_state}", **({"current": market_ok.get("current"), "ma10": market_ok.get("ma10")} if isinstance(market_ok, dict) else {})}
    score += int(m_ok)
    g_pass = industry in top_sectors
    d["G"] = {"pass": g_pass, "value": "⚡板块走强" if g_pass else "板块一般", "desc": "所属行业在5/10/20日板块涨幅前6", "industry": industry}
    score += int(g_pass)
    return score, d
