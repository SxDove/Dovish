"""CANSLIM screening orchestration over PostgreSQL and pure analytics."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import time as clock

from sqlalchemy.orm import Session

from app.repositories.financial_reader import SqlFinancialRepository
from app.repositories.industry_reader import SqlIndustryRepository
from app.repositories.market_reader import SqlMarketRepository
from app.repositories.metadata_reader import SqlMetadataRepository
from app.services.analytics.canslim import (
    AVG_GROWTH_MIN, C_GROWTH_MIN, MAX_MARKET_CAP, MIN_MARKET_CAP, ROE_MIN,
    calculate_25day_momentum, calculate_annual_net_income_cagr, calculate_ibd_return, calculate_latest_quarter_profit_qoq,
    percentile_ranks, score_canslim,
)
from app.services.analytics.sector import equal_weight_industry_returns, rank_industries

_CN = timezone(timedelta(hours=8))
_EQUAL_WEIGHT = "932535.CSI"
_FILTER_MIN = 50e8
_FILTER_MAX = 3000e8


def _f(value, default=0.0):
    try:
        return default if value is None else float(value)
    except (TypeError, ValueError):
        return default


class CanslimScreeningService:
    def __init__(self, session: Session):
        self.session = session
        self.metadata = SqlMetadataRepository(session)
        self.market = SqlMarketRepository(session)
        self.financial = SqlFinancialRepository(session)
        self.industry = SqlIndustryRepository(session)

    def screen(
        self, trade_date: date | None = None, min_score: int = 5,
        instruments: dict[str, object] | None = None,
    ) -> dict:
        started = clock.perf_counter()
        chosen = trade_date or self.market.get_latest_trade_date("daily_basic")
        if chosen is None:
            return {"stocks": [], "stocks_all": [], "meta": {"error": "daily_basic 无可用交易日"}}
        as_of = datetime.combine(chosen, time(16), tzinfo=_CN).astimezone(timezone.utc)
        calendar_start = chosen - timedelta(days=500)
        # Use dates that actually contain stock prices, not merely open calendar days.
        trade_days = sorted(self.market.existing_trade_dates("daily_price", calendar_start, chosen))
        if not trade_days:
            return {"stocks": [], "stocks_all": [], "meta": {"error": "交易日历为空"}}

        def prior(sessions: int) -> date:
            return trade_days[-1 - min(sessions, len(trade_days) - 1)]

        anchors = {"now": chosen, "d250": prior(250), "d125": prior(125), "d50": prior(50), "d5": prior(5), "d10": prior(10), "d20": prior(20)}
        snapshot_dates = sorted(set(anchors.values()))
        snapshots = {day: {} for day in snapshot_dates}
        for code, day, close, pct, vol, amount in self.market.get_close_snapshots(snapshot_dates):
            snapshots[day][code] = {"close": _f(close), "pct": _f(pct), "vol": _f(vol), "amount": _f(amount)}
        now = snapshots[chosen]
        basics = self.market.get_daily_basics_by_date(chosen, as_of)
        if instruments is None:
            instruments = {item.ts_code: item for item in self.metadata.list_instruments(asset_type="stock", list_status="L")}
        one_year_ago = chosen - timedelta(days=365)
        filter_stats = {}

        raw_rows = []
        for basic in basics:
            code = basic.ts_code
            inst, quote = instruments.get(code), now.get(code)
            if inst is None or quote is None or quote["vol"] <= 0 or quote["close"] < 5:
                continue
            if "ST" in inst.name.upper() or "退" in inst.name or code.startswith(("68", "30")):
                continue
            if inst.list_date is not None and inst.list_date > one_year_ago:
                continue
            if quote["amount"] < 400_000_000:
                continue
            raw_rows.append((basic, inst, quote, _f(basic.circulating_market_cap_cny)))
        total_raw = len(raw_rows)
        filter_stats["基础/价格/上市/流动性"] = total_raw
        candidates = [row for row in raw_rows if _FILTER_MIN <= row[3] <= _FILTER_MAX]
        filter_stats["市值50亿~3000亿"] = len(candidates)

        # Full-market IBD weighted return and percentile RPS.
        raw_returns = {}
        now_day, d250, d125, d50 = (snapshots[anchors[key]] for key in ("now", "d250", "d125", "d50"))
        for code, quote in now_day.items():
            a, b, c = d250.get(code), d125.get(code), d50.get(code)
            if not a or not b or not c:
                continue
            weighted = calculate_ibd_return(quote["close"], a["close"], b["close"], c["close"])
            if weighted is not None:
                raw_returns[code] = weighted
        rps_map = percentile_ranks(raw_returns)

        # Industry-relative RPS and 5/10/20-day sector strength.
        industry_by_code = self.industry.industry_map_as_of(chosen)
        sector_members = {}
        for code in raw_returns:
            industry = industry_by_code.get(code)
            if industry:
                sector_members.setdefault(industry, []).append(code)
        sector_pct = {}
        sector_rank = {}
        for members in sector_members.values():
            ordered = sorted(members, key=lambda code: rps_map.get(code, 0), reverse=True)
            for index, code in enumerate(ordered):
                sector_pct[code] = (index + 1) / len(ordered)
                sector_rank[code] = (index + 1, len(ordered))
        s5, s10, s20 = (snapshots[anchors[key]] for key in ("d5", "d10", "d20"))
        period_industry_returns = {}
        for label, base in (("d5", s5), ("d10", s10), ("d20", s20)):
            stock_returns = {
                c: now[c]["close"] / base[c]["close"] - 1
                for members in sector_members.values() for c in members
                if c in now and c in base and base[c]["close"] > 0
            }
            period_industry_returns[label] = equal_weight_industry_returns(stock_returns, industry_by_code)
        industry_names = set().union(*(returns.keys() for returns in period_industry_returns.values()))
        sector_returns = {
            industry: {
                **{label: period_industry_returns[label].get(industry, 0.0) for label in ("d5", "d10", "d20")},
                "avg": sum(period_industry_returns[label].get(industry, 0.0) for label in ("d5", "d10", "d20")) / 3,
            }
            for industry in industry_names
        }
        sectors_sorted = [name for name, _ in rank_industries({name: values["avg"] for name, values in sector_returns.items()}, ascending=False)]
        top_sectors = set(sectors_sorted[:6])
        top30 = set(sectors_sorted[:30])
        candidates = [row for row in candidates if (industry_by_code.get(row[0].ts_code) in top30 if top30 else True) and sector_pct.get(row[0].ts_code, 0) <= 0.5]
        filter_stats["G板块前30+L前50%"] = len(candidates)

        # Financial points: latest q_profit_yoy, latest annual ROE, three annual incomes.
        codes = [row[0].ts_code for row in candidates]
        fin_start = chosen - timedelta(days=365 * 3 + 31)
        indicator_rows = self.financial.get_indicator_points_for_codes(codes, as_of, fin_start)
        by_code = {}
        for row in indicator_rows:
            by_code.setdefault(row.ts_code, []).append(row)
        financial = {}
        for code, rows in by_code.items():
            fin = {}
            annual = [row for row in rows if row.end_date.month == 12 and row.end_date.day == 31 and row.roe_pct is not None]
            roe_row = annual[0] if annual else next((row for row in rows if row.roe_pct is not None), None)
            if roe_row:
                fin["roe"] = round(_f(roe_row.roe_pct), 2)
            financial[code] = fin
        income_points = self.financial.get_annual_income_points(codes, as_of, fin_start)
        annual_values = {}
        for row in income_points:
            if row.ts_code not in annual_values: annual_values[row.ts_code] = []
            if row.end_date not in [item[0] for item in annual_values[row.ts_code]] and row.net_income_attributable_cny is not None:
                annual_values[row.ts_code].append((row.end_date, _f(row.net_income_attributable_cny)))
        for code, fin in financial.items():
            points = sorted(annual_values.get(code, []))
            cagr = calculate_annual_net_income_cagr([value for _, value in points])
            fin["avg_growth_5yr"] = cagr["value_pct"]
            fin["cagr_years"] = cagr["years"]
            fin["cagr_note"] = cagr["note"]
        quarterly_points = self.financial.get_quarterly_income_points(codes, as_of, fin_start)
        quarterly_values = {}
        for row in quarterly_points:
            bucket = quarterly_values.setdefault(row.ts_code, {})
            if row.end_date not in bucket and row.net_income_attributable_cny is not None:
                bucket[row.end_date] = _f(row.net_income_attributable_cny)
        for code, fin in financial.items():
            qoq = calculate_latest_quarter_profit_qoq(list(quarterly_values.get(code, {}).items()))
            fin["profit_qoq_pct"] = qoq.get("value_pct")
            for key in ("latest_end_date", "previous_end_date", "latest_single_quarter_cny", "previous_single_quarter_cny"):
                if key in qoq:
                    fin[key] = qoq[key]
        # Negative gate, then C or A or loose A.
        financial = {code: fin for code, fin in financial.items() if not ((fin.get("roe") is not None and fin["roe"] < 0) or (fin.get("profit_qoq_pct") is not None and fin["profit_qoq_pct"] < 0) or (fin.get("avg_growth_5yr") is not None and fin["avg_growth_5yr"] < 0))}
        kept = []
        for code, fin in financial.items():
            eps, roe, growth = fin.get("profit_qoq_pct"), fin.get("roe"), fin.get("avg_growth_5yr")
            c_pass = eps is not None and eps >= C_GROWTH_MIN
            a_pass = roe is not None and roe >= ROE_MIN and growth is not None and growth >= AVG_GROWTH_MIN
            a_loose = eps is not None and eps > 15 and roe is not None and roe > 10 and growth is not None and growth > 10
            if c_pass or a_pass or a_loose:
                kept.append(code)
        candidate_codes = set(kept)
        candidates = [row for row in candidates if row[0].ts_code in candidate_codes]
        filter_stats["C/A门控后"] = len(candidates)

        # Price history for N/I dimensions.
        series_rows = self.market.get_close_series_for_codes(list(candidate_codes), trade_days[0], chosen)
        closes_by_code = {}
        for code, day, close in series_rows:
            closes_by_code.setdefault(code, []).append(_f(close))
        charts = {}
        for code in candidate_codes:
            closes = closes_by_code.get(code, [])
            if not closes:
                charts[code] = {"near_high_ratio": 0, "gain_from_low": 0, "momentum_annualized": 0, "momentum_r2": 0, "momentum_score": 0}; continue
            current = closes[-1]; high = max(closes[-250:]); low = min(closes[-250:]); mom = calculate_25day_momentum(closes)
            charts[code] = {"near_high_ratio": current / high if high > 0 else 0, "gain_from_low": (current - low) / low if low > 0 else 0, "momentum_annualized": mom["annualized"], "momentum_r2": mom["r_squared"], "momentum_score": mom["score"]}

        # M: single equal-weight index MA10 from PostgreSQL.
        index_rows = self.market.get_index_daily(_EQUAL_WEIGHT, chosen - timedelta(days=60), chosen, as_of)
        index_closes = [_f(item.close_points) for item in index_rows if item.close_points is not None]
        if len(index_closes) >= 10:
            current_idx, ma10 = index_closes[-1], sum(index_closes[-10:]) / 10
            above = current_idx > ma10
            market = {"ok": above, "state": "正常" if above else "走弱", "count": int(above), "total": 1, "index_code": _EQUAL_WEIGHT, "index_name": "全指等权", "current": round(current_idx, 3), "ma10": round(ma10, 3), "tip": f"全指等权{'站上' if above else '跌破'}MA10"}
        else:
            market = {"ok": False, "state": "数据不足", "count": 0, "total": 1, "index_code": _EQUAL_WEIGHT, "index_name": "全指等权", "tip": "全指等权日线不足10条"}

        scored = []
        for basic, inst, quote, circ_mv in candidates:
            code = basic.ts_code
            rps = rps_map.get(code, 0)
            rank, total = sector_rank.get(code, (0, 0))
            industry = industry_by_code.get(code, "")
            score, details = score_canslim(code.split(".")[0], inst.name, circ_mv, _f(basic.turnover_rate_pct), rps, market, financial[code], charts[code], industry=industry, top_sectors=top_sectors, sector_rps=round((1 - sector_pct.get(code, 0.5)) * 100, 1), sector_rank=rank, sector_count=total)
            details["流通市值"] = f"{circ_mv / 1e8:.1f}亿"; details["换手率"] = f"{_f(basic.turnover_rate_pct):.2f}%"; details["RPS"] = rps
            scored.append({"code": code.split(".")[0], "ts_code": code, "name": inst.name, "score": score, "industry": industry, "price": round(quote["close"], 2), "change_pct": round(quote["pct"], 2), "details": details})
        scored.sort(key=lambda item: (-item["score"], -item["details"].get("RPS", 0)))
        high = [item for item in scored if item["score"] >= min_score]
        elapsed = round(clock.perf_counter() - started, 3)
        return {"stocks": high, "stocks_all": scored, "meta": {
            "trade_date": chosen.isoformat(), "source": "postgresql", "elapsed": elapsed, "cached_at": datetime.now(_CN).isoformat(timespec="seconds"),
            "total_screened": len([item for item in scored if item["score"] >= 3]), "total_high_score": len(high), "total_all": total_raw,
            "total_rps_base": len(rps_map), "filter_stats": filter_stats, "min_score": min_score,
            "rps_window": f"IBD三窗口(250d×63%+125d×21%+50d×16%)；250d实际使用{len(trade_days)-1}个可得区间", "rps_note": f"数据库可得{len(trade_days)}个交易日，250日锚点取最早可得日",
            "cagr_note": "使用数据库三年利润表的可得年度点；通常为3个年报点=2个年度增长区间", "market_rule": f"{_EQUAL_WEIGHT} 全指等权 MA10单指标",
            "industry_standard": "SW2021_L1", "market_ok": market["ok"], "market_state": market["state"], "market_count": market["count"], "market_tip": market["tip"], "market_trend": market,
            "sector_rankings": {name: sector_returns[name] for name in sectors_sorted[:30]}, "top_sectors": sorted(top_sectors),
            "data_source": "postgresql", "from_cache": False,
        }}

    def available_dates(self, limit: int = 15) -> dict:
        """Return recent trade dates that actually contain A-share prices."""
        dates = sorted(self.market.existing_trade_dates("daily_price", date(2025, 1, 1), date.today()), reverse=True)[:limit]
        return {
            "dates": [{"date": item.strftime("%Y%m%d"), "cached_at": item.isoformat(), "elapsed": 0, "count": None} for item in dates],
            "source": "postgresql",
        }

    def lookup(self, code: str, trade_date: date | None = None) -> dict:
        """Look up one normalized stock code in the current CANSLIM scan result."""
        normalized = code.strip().upper()
        if "." not in normalized:
            normalized += ".SH" if normalized.startswith(("6", "9")) else ".SZ"
        result = self.screen(trade_date=trade_date)
        for stock in result.get("stocks_all", []):
            if stock.get("ts_code") == normalized:
                meta = result["meta"]
                return {"found": True, "stock": stock, "meta": meta, "cache_date": meta.get("trade_date")}
        return {"found": False, "code": code, "msg": "该股票未通过当前 CANSLIM 财务与过滤门控"}

    def sector_rankings(self, trade_date: date | None = None) -> dict:
        """Return industry strength rankings calculated by the CANSLIM scan."""
        meta = self.screen(trade_date=trade_date).get("meta", {})
        return {"rankings": meta.get("sector_rankings", {}), "top_sectors": meta.get("top_sectors", []), "source": "postgresql"}
