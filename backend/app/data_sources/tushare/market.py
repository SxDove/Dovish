"""Tushare market adapters normalized to Dovish units.

The provider returns daily prices in hands/kiloyuan. Canonical rows use shares
and CNY. This module performs no database or cache operations.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable

from app.data_sources.tushare.client import get_client
from app.data_sources.tushare.normalization import clean_value, parse_date, source_hash, to_decimal

_CN_TZ = timezone(timedelta(hours=8))
_MARKET_CLOSE = time(16, 0)


@dataclass(frozen=True)
class MarketBatch:
    dataset: str
    provider: str
    records: list[dict[str, Any]]
    fetched_at: datetime
    request_params: dict[str, Any]
    trade_date: date


@dataclass(frozen=True)
class IndexDailyBatch:
    dataset: str
    provider: str
    records: list[dict[str, Any]]
    fetched_at: datetime
    request_params: dict[str, Any]


@dataclass(frozen=True)
class EtfDailyBatch:
    dataset: str
    provider: str
    records: list[dict[str, Any]]
    fetched_at: datetime
    request_params: dict[str, Any]


def _d(value: Any, multiplier: str | int | Decimal = 1) -> Decimal | None:
    return to_decimal(value, multiplier)


def _close_available_at(trade_date: date) -> datetime:
    """Conservative daily availability: 16:00 China time, stored as UTC."""
    local = datetime.combine(trade_date, _MARKET_CLOSE, tzinfo=_CN_TZ)
    return local.astimezone(timezone.utc)


class TushareMarketSource:
    provider = "tushare"

    def __init__(self, client_factory: Callable = get_client):
        self._client_factory = client_factory

    def _fetch(self, dataset: str, trade_date: date) -> MarketBatch:
        client = self._client_factory()
        client.wait_for_rate_limit()
        raw = getattr(client.pro, dataset)(trade_date=trade_date.strftime("%Y%m%d"))
        rows = [] if raw is None else raw.to_dict(orient="records")
        records = [self._normalize(dataset, row, trade_date) for row in rows]
        return MarketBatch(dataset, self.provider, records, datetime.now(timezone.utc), {"trade_date": trade_date.isoformat()}, trade_date)

    def fetch_daily_price(self, trade_date: date) -> MarketBatch:
        return self._fetch("daily", trade_date)

    def fetch_adj_factor(self, trade_date: date) -> MarketBatch:
        return self._fetch("adj_factor", trade_date)

    def fetch_daily_basic(self, trade_date: date) -> MarketBatch:
        return self._fetch("daily_basic", trade_date)

    def fetch_index_daily(self, ts_code: str, start_date: date, end_date: date) -> IndexDailyBatch:
        code = ts_code.strip().upper()
        params = {"ts_code": code, "start_date": start_date.strftime("%Y%m%d"), "end_date": end_date.strftime("%Y%m%d")}
        client = self._client_factory()
        client.wait_for_rate_limit()
        raw = client.pro.index_daily(**params)
        rows = [] if raw is None else raw.to_dict(orient="records")
        records = [self._normalize_index(row) for row in rows]
        return IndexDailyBatch("index_daily", self.provider, records, datetime.now(timezone.utc), {"ts_code": code, "start_date": start_date.isoformat(), "end_date": end_date.isoformat()})

    def fetch_etf_daily(self, ts_code: str, start_date: date, end_date: date) -> EtfDailyBatch:
        code = ts_code.strip().upper()
        params = {"ts_code": code, "start_date": start_date.strftime("%Y%m%d"), "end_date": end_date.strftime("%Y%m%d")}
        client = self._client_factory()
        client.wait_for_rate_limit()
        raw = client.pro.fund_daily(**params)
        rows = [] if raw is None else raw.to_dict(orient="records")
        records = sorted((self._normalize_etf(row) for row in rows), key=lambda item: item["trade_date"])
        return EtfDailyBatch("etf_daily", self.provider, records, datetime.now(timezone.utc), {"ts_code": code, "start_date": start_date.isoformat(), "end_date": end_date.isoformat()})

    def _normalize_etf(self, raw: dict[str, Any]) -> dict[str, Any]:
        ts_code = str(clean_value(raw.get("ts_code")) or "").strip().upper()
        trade_date = parse_date(raw.get("trade_date"))
        if not ts_code or trade_date is None:
            raise ValueError("invalid etf_daily identity")
        values = {
            "open_price_cny": _d(raw.get("open")), "high_price_cny": _d(raw.get("high")), "low_price_cny": _d(raw.get("low")),
            "close_price_cny": _d(raw.get("close")), "prev_close_price_cny": _d(raw.get("pre_close")), "price_change_cny": _d(raw.get("change")),
            "price_change_pct": _d(raw.get("pct_chg")), "volume_shares": _d(raw.get("vol"), 100), "amount_cny": _d(raw.get("amount"), 1000),
        }
        row = {"ts_code": ts_code, "trade_date": trade_date, **values, "source": self.provider, "available_at": _close_available_at(trade_date)}
        row["source_hash"] = source_hash({k: (str(v) if isinstance(v, Decimal) else v.isoformat() if hasattr(v, "isoformat") else v) for k, v in row.items() if k not in {"source", "available_at"}})
        return row

    def _normalize_index(self, raw: dict[str, Any]) -> dict[str, Any]:
        ts_code = str(clean_value(raw.get("ts_code")) or "").strip().upper()
        trade_date = parse_date(raw.get("trade_date"))
        if not ts_code or trade_date is None:
            raise ValueError("invalid index_daily identity")
        values = {
            "open_points": _d(raw.get("open")), "high_points": _d(raw.get("high")), "low_points": _d(raw.get("low")),
            "close_points": _d(raw.get("close")), "prev_close_points": _d(raw.get("pre_close")), "change_points": _d(raw.get("change")),
            "price_change_pct": _d(raw.get("pct_chg")), "volume_shares": _d(raw.get("vol"), 100), "amount_cny": _d(raw.get("amount"), 1000),
        }
        row = {"ts_code": ts_code, "trade_date": trade_date, **values, "source": self.provider, "available_at": _close_available_at(trade_date)}
        row["source_hash"] = source_hash({k: (str(v) if isinstance(v, Decimal) else v.isoformat() if hasattr(v, "isoformat") else v) for k, v in row.items() if k not in {"source", "available_at"}})
        return row

    def _normalize(self, dataset: str, raw: dict[str, Any], trade_date: date) -> dict[str, Any]:
        source = self.provider
        available = _close_available_at(trade_date)
        ts_code = str(clean_value(raw.get("ts_code")) or "").strip().upper()
        if not ts_code or parse_date(raw.get("trade_date")) != trade_date:
            raise ValueError(f"invalid {dataset} identity for {trade_date}: {ts_code}")
        if dataset == "daily":
            values = {
                "open_price_cny": _d(raw.get("open")), "high_price_cny": _d(raw.get("high")),
                "low_price_cny": _d(raw.get("low")), "close_price_cny": _d(raw.get("close")),
                "prev_close_price_cny": _d(raw.get("pre_close")), "price_change_cny": _d(raw.get("change")),
                "price_change_pct": _d(raw.get("pct_chg")), "volume_shares": _d(raw.get("vol"), 100),
                "amount_cny": _d(raw.get("amount"), 1000),
            }
        elif dataset == "adj_factor":
            values = {"adjustment_factor": _d(raw.get("adj_factor"))}
        elif dataset == "daily_basic":
            values = {
                "close_price_cny": _d(raw.get("close")), "turnover_rate_pct": _d(raw.get("turnover_rate")),
                "free_float_turnover_rate_pct": _d(raw.get("turnover_rate_f")), "volume_ratio": _d(raw.get("volume_ratio")),
                "pe_ratio": _d(raw.get("pe")), "pe_ttm_ratio": _d(raw.get("pe_ttm")), "pb_ratio": _d(raw.get("pb")),
                "ps_ratio": _d(raw.get("ps")), "ps_ttm_ratio": _d(raw.get("ps_ttm")),
                "dividend_yield_pct": _d(raw.get("dv_ratio")), "dividend_yield_ttm_pct": _d(raw.get("dv_ttm")),
                "total_shares": _d(raw.get("total_share"), 10000), "float_shares": _d(raw.get("float_share"), 10000),
                "free_float_shares": _d(raw.get("free_share"), 10000),
                "total_market_cap_cny": _d(raw.get("total_mv"), 10000),
                "circulating_market_cap_cny": _d(raw.get("circ_mv"), 10000),
            }
        else:
            raise ValueError(f"unsupported market dataset: {dataset}")
        row = {"ts_code": ts_code, "trade_date": trade_date, **values, "source": source}
        row["source_hash"] = source_hash({k: (str(v) if isinstance(v, Decimal) else v) for k, v in row.items() if k != "source"})
        row["available_at"] = available
        return row
