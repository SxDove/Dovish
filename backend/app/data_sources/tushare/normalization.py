"""Shared value conversion for Tushare provider payloads."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from typing import Any

import pandas as pd


def clean_value(value: Any) -> Any:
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


def parse_date(value: Any) -> date | None:
    clean = clean_value(value)
    if clean in (None, ""):
        return None
    text = str(clean).strip()
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unsupported date format from Tushare: {value!r}")


def source_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def to_decimal(value: Any, multiplier: str | int | Decimal = 1) -> Decimal | None:
    clean = clean_value(value)
    if clean in (None, ""):
        return None
    try:
        return Decimal(str(clean)) * Decimal(str(multiplier))
    except (InvalidOperation, ValueError):
        return None


def fetched_now() -> datetime:
    return datetime.now(timezone.utc)
