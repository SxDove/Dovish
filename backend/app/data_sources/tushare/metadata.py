"""Tushare metadata collection and normalization.

This layer only talks to Tushare and converts provider payloads into Dovish's
canonical metadata dictionaries. It does not open database sessions.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
import math
from typing import Any, Iterable

import pandas as pd

from app.data_sources.tushare.client import get_client

STOCK_STATUSES = ("L", "D", "P")
FUND_MARKETS = ("E",)
INDEX_MARKETS = ("SSE", "SZSE", "BSE", "CSI", "CNI", "SW")

EXCHANGE_BY_SUFFIX = {
    "SH": "SSE",
    "SZ": "SZSE",
    "BJ": "BSE",
    "CSI": "CSI",
    "CNI": "CNI",
    "SI": "SW",
    "OF": "OF",
}


@dataclass(frozen=True)
class MetadataBatch:
    dataset: str
    provider: str
    records: list[dict[str, Any]]
    fetched_at: datetime
    request_params: dict[str, Any]


def _clean(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    item = getattr(value, "item", None)
    return item() if callable(item) else value


def _parse_date(value: Any) -> date | None:
    clean = _clean(value)
    if clean in (None, ""):
        return None
    text = str(clean).strip()
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unsupported date format from Tushare: {value!r}")


def _source_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _exchange_for(ts_code: str) -> str:
    suffix = ts_code.rsplit(".", 1)[-1].upper() if "." in ts_code else ""
    return EXCHANGE_BY_SUFFIX.get(suffix, suffix or "UNKNOWN")


class TushareMetadataSource:
    """Collect reference metadata from Tushare Pro."""

    provider = "tushare"

    def _query(self, api_name: str, **params: Any) -> pd.DataFrame:
        ts = get_client()
        ts.wait_for_rate_limit()
        result = getattr(ts.pro, api_name)(**params)
        return result if result is not None else pd.DataFrame()

    def fetch_instruments(self) -> MetadataBatch:
        fetched_at = datetime.now(timezone.utc)
        records: list[dict[str, Any]] = []

        for status in STOCK_STATUSES:
            frame = self._query("stock_basic", list_status=status)
            for raw in frame.to_dict(orient="records"):
                records.append(self._normalize_instrument(raw, "stock", status, fetched_at))

        for market in FUND_MARKETS:
            frame = self._query("fund_basic", market=market)
            for raw in frame.to_dict(orient="records"):
                status = str(_clean(raw.get("status")) or "") or None
                records.append(self._normalize_instrument(raw, "fund", status, fetched_at))

        for market in INDEX_MARKETS:
            frame = self._query("index_basic", market=market)
            for raw in frame.to_dict(orient="records"):
                records.append(self._normalize_instrument(raw, "index", "L", fetched_at))

        # ts_code is the canonical unique key. De-duplicate defensively.
        deduped = {row["ts_code"]: row for row in records}
        return MetadataBatch(
            dataset="instruments",
            provider=self.provider,
            records=list(deduped.values()),
            fetched_at=fetched_at,
            request_params={
                "stock_statuses": list(STOCK_STATUSES),
                "fund_markets": list(FUND_MARKETS),
                "index_markets": list(INDEX_MARKETS),
            },
        )

    def _normalize_instrument(
        self,
        raw: dict[str, Any],
        asset_type: str,
        list_status: str | None,
        fetched_at: datetime,
    ) -> dict[str, Any]:
        cleaned_raw = {str(key): _clean(value) for key, value in raw.items()}
        ts_code = str(cleaned_raw.get("ts_code") or "").strip().upper()
        if not ts_code:
            raise ValueError(f"Tushare {asset_type} metadata missing ts_code")
        symbol = str(cleaned_raw.get("symbol") or ts_code.split(".")[0]).strip()
        name = str(cleaned_raw.get("name") or "").strip()
        if not name:
            raise ValueError(f"Tushare metadata missing name for {ts_code}")
        row = {
            "ts_code": ts_code,
            "symbol": symbol,
            "name": name,
            "asset_type": asset_type,
            "exchange": _exchange_for(ts_code),
            "market": str(cleaned_raw.get("market")) if cleaned_raw.get("market") is not None else None,
            "industry": str(cleaned_raw.get("industry")) if asset_type == "stock" and cleaned_raw.get("industry") is not None else None,
            "list_status": list_status,
            "list_date": _parse_date(cleaned_raw.get("list_date")),
            "delist_date": _parse_date(cleaned_raw.get("delist_date")),
            "source": self.provider,
            "source_extra": cleaned_raw,
            "available_at": fetched_at,
        }
        row["source_hash"] = _source_hash({k: v for k, v in row.items() if k != "available_at"})
        return row

    def fetch_trade_calendar(
        self,
        start_date: date,
        end_date: date,
        exchanges: Iterable[str] = ("SSE",),
    ) -> MetadataBatch:
        fetched_at = datetime.now(timezone.utc)
        exchange_list = [exchange.strip().upper() for exchange in exchanges if exchange.strip()]
        records: list[dict[str, Any]] = []
        for exchange in exchange_list:
            frame = self._query(
                "trade_cal",
                exchange=exchange,
                start_date=start_date.strftime("%Y%m%d"),
                end_date=end_date.strftime("%Y%m%d"),
            )
            for raw in frame.to_dict(orient="records"):
                cal_date = _parse_date(raw.get("cal_date"))
                if cal_date is None:
                    continue
                iso = int(raw.get("is_open") or 0)
                row = {
                    "exchange": exchange,
                    "cal_date": cal_date,
                    "is_open": bool(iso),
                    "pretrade_date": _parse_date(raw.get("pretrade_date")),
                    "source": self.provider,
                    "available_at": fetched_at,
                }
                row["source_hash"] = _source_hash({k: v for k, v in row.items() if k != "available_at"})
                records.append(row)
        return MetadataBatch(
            dataset="trade_calendar",
            provider=self.provider,
            records=records,
            fetched_at=fetched_at,
            request_params={
                "exchanges": exchange_list,
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            },
        )
