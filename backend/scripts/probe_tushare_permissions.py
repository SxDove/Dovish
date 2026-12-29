"""Probe the current Tushare token with tiny read-only requests.

Usage (from repository root):
    backend/.venv/Scripts/python.exe backend/scripts/probe_tushare_permissions.py

The token is read through app.core.config and is never printed.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

import tushare as ts  # noqa: E402

from app.core.config import get_settings  # noqa: E402


def classify_error(message: str) -> str:
    if any(token in message for token in ("没有接口", "权限", "积分")):
        return "no_permission"
    if any(token in message for token in ("频率", "每分钟")):
        return "rate_limited"
    if any(token in message for token in ("最多", "最大")):
        return "param_or_limit"
    return "error"


def main() -> int:
    settings = get_settings()
    if not settings.tushare_token:
        print("TUSHARE_TOKEN is not configured")
        return 2

    pro = ts.pro_api(settings.tushare_token)
    calendar = pro.trade_cal(exchange="SSE", start_date="20261201", end_date="20261228")
    open_days = calendar[calendar["is_open"] == 1].sort_values("cal_date") if calendar is not None and not calendar.empty else None
    latest = str(open_days["cal_date"].max()) if open_days is not None and not open_days.empty else "20261218"
    recent_days = open_days[open_days["cal_date"] <= latest] if open_days is not None and not open_days.empty else None
    start = str(recent_days["cal_date"].iloc[max(0, len(recent_days) - 6)]) if recent_days is not None and not recent_days.empty else "20261215"
    print(f"# Reference window: {start}..{latest}")

    probes = [
        ("stock_basic", {"list_status": "L"}),
        ("trade_cal", {"exchange": "SSE", "start_date": "20261201", "end_date": "20261228"}),
        ("daily", {"ts_code": "000001.SZ", "start_date": start, "end_date": latest}),
        ("daily_basic", {"ts_code": "000001.SZ", "start_date": start, "end_date": latest}),
        ("adj_factor", {"ts_code": "000001.SZ", "start_date": start, "end_date": latest}),
        ("weekly", {"ts_code": "000001.SZ", "start_date": "20261101", "end_date": latest}),
        ("monthly", {"ts_code": "000001.SZ", "start_date": "20260101", "end_date": latest}),
        ("stk_limit", {"ts_code": "000001.SZ", "start_date": start, "end_date": latest}),
        ("suspend_d", {"ts_code": "000001.SZ", "start_date": start, "end_date": latest}),
        ("income", {"ts_code": "000001.SZ", "start_date": "20250101", "end_date": latest}),
        ("balancesheet", {"ts_code": "000001.SZ", "start_date": "20250101", "end_date": latest}),
        ("cashflow", {"ts_code": "000001.SZ", "start_date": "20250101", "end_date": latest}),
        ("fina_indicator", {"ts_code": "000001.SZ", "start_date": "20250101", "end_date": latest}),
        ("forecast", {"ts_code": "000001.SZ", "start_date": "20250101", "end_date": latest}),
        ("express", {"ts_code": "000001.SZ", "start_date": "20250101", "end_date": latest}),
        ("fina_mainbz", {"ts_code": "000001.SZ", "start_date": "20250101", "end_date": latest}),
        ("index_basic", {"market": "SSE"}),
        ("index_daily", {"ts_code": "000001.SH", "start_date": start, "end_date": latest}),
        ("fund_basic", {"market": "E"}),
        ("fund_daily", {"ts_code": "510300.SH", "start_date": start, "end_date": latest}),
        ("fund_nav", {"ts_code": "510300.SH", "start_date": start, "end_date": latest}),
        ("moneyflow", {"ts_code": "000001.SZ", "start_date": start, "end_date": latest}),
        ("moneyflow_hsgt", {"start_date": start, "end_date": latest}),
        ("margin", {"exchange": "SSE", "start_date": start, "end_date": latest}),
        ("top_list", {"trade_date": latest}),
        ("limit_list_d", {"trade_date": latest}),
        ("major_news", {"start_date": start, "end_date": latest}),
        ("news", {"src": "sina", "start_date": "2026-12-20 09:00:00", "end_date": "2026-12-20 18:00:00"}),
        ("stk_mins", {"ts_code": "000001.SZ", "freq": "5min", "start_date": "2026-12-18 09:30:00", "end_date": "2026-12-18 10:00:00"}),
        ("ths_index", {"exchange": "A", "type": "N"}),
    ]

    print("api\tstate\trows\tnote")
    for name, kwargs in probes:
        state, rows, note = "ok", 0, ""
        try:
            df = getattr(pro, name)(**kwargs)
            rows = 0 if df is None else len(df)
            if rows == 0:
                state = "empty"
        except Exception as exc:
            message = str(exc).replace("\n", " ")
            state = classify_error(message)
            note = message[:140]
        print(f"{name}\t{state}\t{rows}\t{note}")
        time.sleep(0.16)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

