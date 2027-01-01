"""Tushare Shenwan 2021 industry classifications and membership intervals."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable

from app.data_sources.tushare.client import get_client
from app.data_sources.tushare.normalization import clean_value, parse_date, source_hash

_CN = timezone(timedelta(hours=8))


class TushareIndustrySource:
    provider = "tushare"

    def __init__(self, client_factory: Callable = get_client):
        self._client_factory = client_factory

    @staticmethod
    def _text(value: Any, default: str = "") -> str:
        clean = clean_value(value)
        return default if clean is None else str(clean).strip()

    @staticmethod
    def _available_at(effective: date) -> datetime:
        return datetime.combine(effective, time(16), tzinfo=_CN).astimezone(timezone.utc)

    def _call(self, api: str, **params):
        client = self._client_factory()
        client.wait_for_rate_limit()
        raw = getattr(client.pro, api)(**params)
        return [] if raw is None else raw.to_dict(orient="records")

    def fetch_l1_classifications(self, src_version: str = "SW2021") -> list[dict[str, Any]]:
        rows = self._call("index_classify", level="L1", src=src_version)
        now = datetime.now(timezone.utc)
        records = []
        for raw in rows:
            index_code = self._text(raw.get("index_code")).upper()
            if not index_code:
                raise ValueError("invalid index_classify row: missing index_code")
            row = {
                "index_code": index_code,
                "industry_name": self._text(raw.get("industry_name")),
                "level": self._text(raw.get("level")),
                "industry_code": self._text(raw.get("industry_code")),
                "is_pub": self._text(raw.get("is_pub")) or None,
                "parent_code": self._text(raw.get("parent_code")) or None,
                "src_version": src_version,
                "source": self.provider,
                "available_at": now,
            }
            row["source_hash"] = source_hash({key: value for key, value in row.items() if key not in {"source", "available_at"}})
            records.append(row)
        return records

    def fetch_l1_members(self, l1_code: str, *, is_new: str, src_version: str = "SW2021") -> list[dict[str, Any]]:
        rows = self._call("index_member_all", l1_code=l1_code, is_new=is_new)
        if len(rows) >= 2000:
            raise ValueError(f"index_member_all returned 2000 rows for {l1_code} is_new={is_new}; split by l2_code")
        records = []
        for raw in rows:
            in_date = parse_date(raw.get("in_date"))
            out_date = parse_date(raw.get("out_date"))
            ts_code = self._text(raw.get("ts_code")).upper()
            l3_code = self._text(raw.get("l3_code")).upper()
            if not ts_code or not l3_code or in_date is None:
                raise ValueError(f"invalid index_member_all identity under {l1_code}")
            row = {
                "l1_code": self._text(raw.get("l1_code")).upper() or l1_code,
                "l3_code": l3_code,
                "ts_code": ts_code,
                "in_date": in_date,
                "out_date": out_date,
                "l1_name": self._text(raw.get("l1_name")),
                "l2_code": self._text(raw.get("l2_code")).upper(),
                "l2_name": self._text(raw.get("l2_name")),
                "l3_name": self._text(raw.get("l3_name")),
                "name": self._text(raw.get("name")),
                "is_new": self._text(raw.get("is_new"), is_new).upper(),
                "src_version": src_version,
                "source": self.provider,
                "available_at": self._available_at(in_date),
            }
            row["source_hash"] = source_hash({key: value for key, value in row.items() if key not in {"source", "available_at"}})
            records.append(row)
        return records
