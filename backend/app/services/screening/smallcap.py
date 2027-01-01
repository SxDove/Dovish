"""Small-cap screening use case: PostgreSQL inputs + pure analytics only."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import time as clock
from sqlalchemy.orm import Session

from app.repositories.financial_reader import SqlFinancialRepository
from app.repositories.market_reader import SqlMarketRepository
from app.repositories.metadata_reader import SqlMetadataRepository
from app.services.analytics.smallcap import DEFAULTS, attach_factor_scores, estimate_deducted_net_profit, passes_financial_filter

_CN_TZ = timezone(timedelta(hours=8))


def _float(value, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


class SmallcapScreeningService:
    def __init__(self, session: Session):
        self.session = session
        self.metadata = SqlMetadataRepository(session)
        self.market = SqlMarketRepository(session)
        self.financial = SqlFinancialRepository(session)

    def screen(
        self, trade_date: date | None = None, *, include_factors: bool = True,
        instruments: dict[str, object] | None = None, **overrides,
    ) -> dict:
        started = clock.perf_counter()
        params = {**DEFAULTS, **{key: value for key, value in overrides.items() if value is not None}}
        chosen_date = trade_date or self.market.get_latest_trade_date("daily_basic")
        meta: dict = {
            "from_cache": False, "source": "postgresql", "trade_date": chosen_date.isoformat() if chosen_date else None,
            "limits": {
                "mv": f"{params['mv_min']:.0f}~{params['mv_max']:.0f}亿（总市值）", "price": f"< {params['price_max']:.0f}元",
                "net_profit": "> 0", "revenue": f"> {params['revenue_min']:.0f}亿", "cut_profit": "> 0（近似推算）",
                "board": "仅主板（剔除创业板/科创板/北交所/ST）", "listed": f"上市满 {int(params['min_list_days'])} 天", "suspended": "剔除停牌股",
            },
            "notes": [],
        }
        if chosen_date is None:
            return {"stocks": [], "stocks_all": [], "meta": {**meta, "error": "daily_basic 无可用交易日"}}
        as_of = datetime.combine(chosen_date, time(16, 0), tzinfo=_CN_TZ).astimezone(timezone.utc)
        basics = self.market.get_daily_basics_by_date(chosen_date, as_of)
        meta["total_market"] = len(basics)
        selected = []
        for item in basics:
            market_cap_yi = _float(item.total_market_cap_cny) / 1e8
            price = _float(item.close_price_cny)
            if params["mv_min"] <= market_cap_yi <= params["mv_max"] and 0 < price < params["price_max"]:
                selected.append((item, market_cap_yi, price))
        meta["after_mv_price"] = len(selected)
        selected = [entry for entry in selected if not entry[0].ts_code.startswith(("300", "301", "688", "8", "92"))]
        if instruments is None:
            instruments = {item.ts_code: item for item in self.metadata.list_instruments(asset_type="stock", list_status="L")}
        filtered = []
        cutoff = chosen_date - timedelta(days=int(params["min_list_days"])) if params["min_list_days"] else None
        for item, market_cap_yi, price in selected:
            instrument = instruments.get(item.ts_code)
            if instrument is None:
                continue
            if params["exclude_st"] and ("ST" in instrument.name.upper() or "退" in instrument.name):
                continue
            if cutoff is not None and instrument.list_date is not None and instrument.list_date > cutoff:
                continue
            filtered.append((item, instrument, market_cap_yi, price))
        filtered.sort(key=lambda entry: entry[2])
        meta["after_name_filter"] = len(filtered)
        candidates = filtered[: int(params["max_fetch"])]
        meta["financial_fetched"] = len(candidates)
        if len(filtered) > len(candidates):
            meta["notes"].append(f"初筛 {len(filtered)} 只，按市值升序检查前 {len(candidates)} 只财务")
        codes = [entry[0].ts_code for entry in candidates]
        financial_start = chosen_date - timedelta(days=365 * 3 + 31)
        latest_income = {statement.ts_code: statement for statement in self.financial.get_latest_income_for_codes(codes, as_of, financial_start)}
        meta["financial_ok"] = len(latest_income)
        meta["periods_source"] = "repository latest available report as of trade_date"
        rows = []
        for basic, instrument, market_cap_yi, price in candidates:
            statement = latest_income.get(basic.ts_code)
            if statement is None:
                continue
            deducted = estimate_deducted_net_profit(statement.raw_payload)
            if not passes_financial_filter(_float(statement.revenue_cny), _float(statement.net_income_cny), deducted, params["revenue_min"]):
                continue
            revenue_yi = _float(statement.revenue_cny) / 1e8
            income_yi = _float(statement.net_income_cny) / 1e8
            deducted_yi = _float(deducted) / 1e8
            pe = round(_float(basic.pe_ttm_ratio), 1)
            pb = round(_float(basic.pb_ratio), 2)
            rows.append({
                "code": basic.ts_code.split(".")[0], "ts_code": basic.ts_code, "name": instrument.name, "industry": instrument.industry or "",
                "price": round(price, 2), "change_pct": 0.0, "total_mv": round(market_cap_yi, 1),
                "circ_mv": round(_float(basic.circulating_market_cap_cny) / 1e8, 1), "pe_ttm": pe or None, "pb": pb or None,
                "revenue": round(revenue_yi, 4), "n_income": round(income_yi, 4), "cut_profit": round(deducted_yi, 4),
                "cut_ratio": round(deducted_yi / income_yi * 100, 1) if income_yi > 0 else None,
                "report_period": statement.end_date.isoformat(),
            })
        rows.sort(key=lambda row: row["total_mv"])
        if rows and include_factors:
            calendar_start = chosen_date - timedelta(days=70)
            trade_days = [item.cal_date for item in self.metadata.get_trade_days(calendar_start, chosen_date, "SSE", True)][-26:]
            prices = self.market.get_daily_prices_for_codes([row["ts_code"] for row in rows], trade_days[0] if trade_days else calendar_start, chosen_date, as_of)
            closes = {row["ts_code"]: [] for row in rows}
            latest_change = {}
            day_set = set(trade_days)
            for price in prices:
                if price.trade_date in day_set and price.close_price_cny is not None:
                    closes[price.ts_code].append(_float(price.close_price_cny))
                    if price.trade_date == chosen_date:
                        latest_change[price.ts_code] = round(_float(price.price_change_pct), 2)
            attach_factor_scores(rows, closes, float(params["min_bars_ratio"]), expected_window=len(trade_days) or 26)
            for row in rows:
                if row["ts_code"] in latest_change:
                    row["change_pct"] = latest_change[row["ts_code"]]
        meta["score_calc"] = sum(1 for row in rows if row.get("score") is not None) if include_factors else 0
        meta["gain_dropped"] = sum(1 for row in rows if row.get("score") is None) if include_factors else 0
        if not include_factors:
            meta["factors_skipped"] = True
        meta["matched"] = len(rows)
        meta["elapsed"] = round(clock.perf_counter() - started, 3)
        meta["cached_at"] = datetime.now(_CN_TZ).isoformat(timespec="seconds")
        return {"stocks": rows, "stocks_all": rows, "meta": meta}
