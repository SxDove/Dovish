"""Trend screening and diagnostics over PostgreSQL and pure analytics."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import time as clock

import numpy as np
from sqlalchemy.orm import Session

from app.data_sources.tushare.client import _normalize_tscode
from app.repositories.market_reader import SqlMarketRepository
from app.repositories.industry_reader import SqlIndustryRepository
from app.repositories.metadata_reader import SqlMetadataRepository
from app.services.analytics import technical
from app.services.analytics.trend import chart_analysis, micro_analysis
from app.services.screening.canslim import CanslimScreeningService

_CN = timezone(timedelta(hours=8))
_EQUAL_WEIGHT = "932535.CSI"


def _f(value, default=0.0):
    try:
        return default if value is None else float(value)
    except (TypeError, ValueError):
        return default


class TrendScreeningService:
    def __init__(self, session: Session):
        self.session = session
        self.metadata = SqlMetadataRepository(session)
        self.market = SqlMarketRepository(session)
        self.canslim = CanslimScreeningService(session)
        self.industry = SqlIndustryRepository(session)

    def _canslim_result(self, trade_date=None):
        return self.canslim.screen(trade_date=trade_date, min_score=5)

    def get_stocks(self, trade_date: date | None = None, min_score: int = 3) -> dict:
        result = self._canslim_result(trade_date)
        stocks = [item for item in result.get("stocks_all", []) if item["score"] >= min_score]
        stocks.sort(key=lambda item: item["score"], reverse=True)
        return {"stocks": stocks, "meta": {"total": len(stocks), "date": result.get("meta", {}).get("trade_date", ""), "source": "postgresql", "canslim_meta": result.get("meta", {})}}

    def _position_sizing(self, chosen: date, as_of: datetime) -> dict:
        rows = self.market.get_index_daily(_EQUAL_WEIGHT, chosen - timedelta(days=180), chosen, as_of)
        close = np.array([_f(x.close_points) for x in rows if x.close_points is not None])
        high = np.array([_f(x.high_points) for x in rows if x.close_points is not None])
        low = np.array([_f(x.low_points) for x in rows if x.close_points is not None])
        volume = np.array([_f(x.volume_shares) / 100 for x in rows if x.close_points is not None])
        if len(close) < 60:
            return {"trend": {"score": 20, "max": 40}, "momentum": {"score": 15, "max": 30}, "volatility": {"score": 10, "max": 20}, "micro": {"score": 5, "max": 10}, "position_ratio": 0.5, "max_positions": 2, "index_code": _EQUAL_WEIGHT}
        trend, momentum = technical.trend_strength(close), technical.momentum_fatigue(close, volume)
        vol_score, coeff = technical.volatility_adjust(high, low, close)
        micro, flight = technical.market_micro(volume), technical.is_capital_flight(close, volume)
        ratio = ((trend + momentum + vol_score + micro) / 100.0) * coeff
        if flight: ratio = min(ratio, 0.3)
        ratio = max(0.0, min(1.0, ratio))
        return {"trend": {"score": trend, "max": 40}, "momentum": {"score": momentum, "max": 30}, "volatility": {"score": vol_score, "max": 20}, "micro": {"score": micro, "max": 10}, "position_ratio": round(ratio, 2), "max_positions": max(1, int(5 * ratio)), "index_code": _EQUAL_WEIGHT, "index_name": "全指等权"}

    def analyze(self, code: str, trade_date: date | None = None) -> dict:
        chosen = trade_date or self.market.get_latest_trade_date("daily_price")
        if chosen is None:
            return {"error": "无可用交易日"}
        ts_code = _normalize_tscode(code)
        as_of = datetime.combine(chosen, time(16), tzinfo=_CN).astimezone(timezone.utc)
        rows = self.market.get_daily_prices(ts_code, chosen - timedelta(days=180), chosen, as_of)
        if not rows:
            return {"version": 3, "code": code, "error": f"数据库无 {ts_code} 行情"}
        dates = [row.trade_date.strftime("%Y%m%d") for row in rows]
        op, hi, lo, cl = (np.array([_f(getattr(row, key)) for row in rows]) for key in ("open_price_cny", "high_price_cny", "low_price_cny", "close_price_cny"))
        # Existing analytics expects volume in hands; canonical storage is shares.
        vo = np.array([_f(row.volume_shares) / 100 for row in rows])
        chart = chart_analysis(dates, op, hi, lo, cl, vo)
        micro = micro_analysis(op, hi, lo, cl, vo)
        scan = self._canslim_result(chosen)
        canslim = next((item for item in scan.get("stocks_all", []) if item.get("ts_code") == ts_code), None)
        detail = {"score": 0, "details": {}, "industry": "", "price": 0, "change_pct": 0}
        if canslim:
            detail = {"score": canslim["score"], "details": canslim["details"], "industry": canslim.get("industry", ""), "price": canslim.get("price", 0), "change_pct": canslim.get("change_pct", 0)}
        return {"version": 3, "code": code, "ts_code": ts_code, "trade_date": chosen.isoformat(), "position_sizing": self._position_sizing(chosen, as_of), "chart": chart, "micro_analysis": micro, "canslim": detail, "source": "postgresql"}

    def get_sector_pool(self, trade_date: date | None = None) -> dict:
        started = clock.perf_counter()
        scan = self._canslim_result(trade_date)
        meta = scan.get("meta", {})
        chosen = date.fromisoformat(meta["trade_date"])
        as_of = datetime.combine(chosen, time(16), tzinfo=_CN).astimezone(timezone.utc)
        rankings = meta.get("sector_rankings", {})
        top_sectors = set()
        for period in ("d5", "d10", "d20"):
            top_sectors.update(sorted(rankings, key=lambda name: rankings[name].get(period, 0), reverse=True)[:6])
        instruments = {item.ts_code: item for item in self.metadata.list_instruments(asset_type="stock", list_status="L")}
        industry_by_code = self.industry.industry_map_as_of(chosen)
        basics = {item.ts_code: item for item in self.market.get_daily_basics_by_date(chosen, as_of)}
        one_year_ago = chosen - timedelta(days=365)
        candidates = []
        for code, inst in instruments.items():
            basic = basics.get(code)
            if basic is None or industry_by_code.get(code) not in top_sectors:
                continue
            if "ST" in inst.name.upper() or "退" in inst.name or code.startswith(("68", "30", "8", "92")) or code.endswith(".BJ"):
                continue
            if inst.list_date is not None and inst.list_date > one_year_ago:
                continue
            circ = _f(basic.circulating_market_cap_cny)
            if not (10e8 <= circ <= 3000e8) or _f(basic.turnover_rate_pct) < 2.0:
                continue
            candidates.append((code, inst, circ, _f(basic.turnover_rate_pct)))
        codes = [item[0] for item in candidates]
        rows = self.market.get_ohlcv_series_for_codes(codes, chosen - timedelta(days=180), chosen, as_of)
        arrays = {}
        for code, day, op, hi, lo, close, vol in rows:
            bucket = arrays.setdefault(code, [[], [], [], [], []])
            for target, value in zip(bucket, (op, hi, lo, close, _f(vol) / 100)):
                target.append(_f(value))
        passed = []
        for code, inst, circ, turnover in candidates:
            values = arrays.get(code)
            if not values or len(values[3]) < 20:
                continue
            result = micro_analysis(*(np.array(item, dtype=float) for item in values))
            peak = result.get("a20_peak10")
            if peak is None or peak <= 45:
                continue
            any_pass = any(item.get("passed") for item in result.get("combos", {}).get("results", []))
            best = result["combos"].get("best")
            passed.append({"code": code.split(".")[0], "ts_code": code, "name": inst.name, "industry": industry_by_code.get(code, ""), "combo_passed": any_pass, "best_combo": best.get("name") if best else None, "best_score": best.get("score", 0) if best else 0, "circ_mv": round(circ / 1e8, 1), "turnover_rate": round(turnover, 2)})
        passed.sort(key=lambda item: item["best_score"], reverse=True)
        return {"stocks": passed, "total": len(passed), "combo_passed": sum(item["combo_passed"] for item in passed), "total_candidates": len(candidates), "filter_stats": {"强势板块内": sum(1 for i in instruments.values() if i.industry in top_sectors), "市值10亿~3000亿+换手≥2%": len(candidates), "近10日A20峰值>45°": len(passed), "六维组合命中": sum(item["combo_passed"] for item in passed)}, "sectors": sorted(top_sectors), "date": chosen.isoformat(), "logic_version": 6, "source": "postgresql", "elapsed": round(clock.perf_counter() - started, 3)}
