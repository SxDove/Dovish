"""Tushare financial adapters. Full statements stay in ``raw_payload`` JSONB."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import threading
import time as clock
from typing import Any, Callable
from collections import deque

from app.data_sources.tushare.client import get_client
from app.data_sources.tushare.normalization import clean_value, parse_date, source_hash, to_decimal

_CN_TZ = timezone(timedelta(hours=8))

# Canonical dataset -> (Tushare endpoint, canonical model table).
FINANCIAL_APIS = {
    "income_statement": "income",
    "balance_sheet": "balancesheet",
    "cash_flow": "cashflow",
    "financial_indicator": "fina_indicator",
}


def latest_completed_report_period(day: date) -> date:
    """Latest statutory-deadline-complete report period (conservative)."""
    if (day.month, day.day) >= (10, 31):
        return date(day.year, 9, 30)
    if (day.month, day.day) >= (8, 31):
        return date(day.year, 6, 30)
    if (day.month, day.day) >= (4, 30):
        return date(day.year, 3, 31)
    return date(day.year - 1, 9, 30)


@dataclass(frozen=True)
class FinancialBatch:
    dataset: str
    provider: str
    records: list[dict[str, Any]]
    fetched_at: datetime
    request_params: dict[str, Any]


def _available_at(ann_date: date) -> datetime:
    # Without an intraday publication timestamp, make the report usable only next day.
    return datetime.combine(ann_date + timedelta(days=1), time(0, 0), tzinfo=_CN_TZ).astimezone(timezone.utc)


def _num(raw: dict[str, Any], key: str) -> Decimal | None:
    return to_decimal(raw.get(key))


def _text(raw: dict[str, Any], key: str, default: str = "") -> str:
    value = clean_value(raw.get(key))
    return default if value in (None, "") else str(value).strip()


class TushareFinancialSource:
    provider = "tushare"

    def __init__(self, client_factory: Callable = get_client, rate_limit_per_minute: int = 180):
        self._client_factory = client_factory
        self._rate_limit = max(1, rate_limit_per_minute)
        self._rate_lock = threading.Lock()
        self._call_times: deque[float] = deque()

    def _wait_for_interface_limit(self) -> None:
        """Financial APIs are capped per interface below the shared client quota."""
        while True:
            with self._rate_lock:
                now = clock.monotonic()
                while self._call_times and now - self._call_times[0] >= 60:
                    self._call_times.popleft()
                if len(self._call_times) < self._rate_limit:
                    self._call_times.append(now)
                    return
                delay = 60 - (now - self._call_times[0]) + 0.05
            clock.sleep(max(delay, 0.05))

    def fetch(self, dataset: str, ts_code: str, start_date: date, end_date: date) -> FinancialBatch:
        if dataset not in FINANCIAL_APIS:
            raise ValueError(f"unsupported financial dataset: {dataset}")
        api = FINANCIAL_APIS[dataset]
        params = {"ts_code": ts_code, "start_date": start_date.strftime("%Y%m%d"), "end_date": end_date.strftime("%Y%m%d")}
        client = self._client_factory()
        self._wait_for_interface_limit()
        client.wait_for_rate_limit()
        raw = getattr(client.pro, api)(**params)
        rows = [] if raw is None else raw.to_dict(orient="records")
        records = self._normalize_rows(dataset, rows)
        return FinancialBatch(dataset, self.provider, records, datetime.now(timezone.utc), {"ts_code": ts_code, "start_date": start_date.isoformat(), "end_date": end_date.isoformat(), "api": api})

    def _normalize_rows(self, dataset: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # Provider data can contain duplicate rows that collapse onto the same
        # upsert key. PostgreSQL rejects a multi-row ON CONFLICT touching the
        # same key twice, so keep the most complete snapshot deterministically.
        best: dict[tuple, tuple[int, dict[str, Any]]] = {}
        for raw in rows:
            normalized = self._normalize(dataset, raw)
            if dataset == "financial_indicator":
                key = (normalized["ts_code"], normalized["end_date"], normalized["ann_date"])
            else:
                key = (normalized["ts_code"], normalized["end_date"], normalized["ann_date"], normalized["report_type"], normalized["update_flag"])
            score = sum(1 for value in normalized["raw_payload"].values() if value is not None)
            if key not in best or score >= best[key][0]:
                best[key] = (score, normalized)
        return [item[1] for item in best.values()]

    def _normalize(self, dataset: str, raw_in: dict[str, Any]) -> dict[str, Any]:
        raw = {str(k): clean_value(v) for k, v in raw_in.items()}
        ts_code = _text(raw, "ts_code").upper()
        end_date = parse_date(raw.get("end_date"))
        ann_date = parse_date(raw.get("f_ann_date")) or parse_date(raw.get("ann_date")) or end_date
        if not ts_code or end_date is None or ann_date is None:
            raise ValueError(f"invalid {dataset} identity: {ts_code}, end={end_date}, ann={ann_date}")
        common: dict[str, Any] = {"ts_code": ts_code, "end_date": end_date, "ann_date": ann_date}
        if dataset == "financial_indicator":
            values = {
                "roe_pct": _num(raw, "roe"), "roe_waa_pct": _num(raw, "roe_waa"), "roe_diluted_pct": _num(raw, "roe_dt"),
                "roa_pct": _num(raw, "roa"), "gross_margin_pct": _num(raw, "grossprofit_margin"),
                "net_margin_pct": _num(raw, "netprofit_margin"), "debt_to_assets_pct": _num(raw, "debt_to_assets"),
                "current_ratio": _num(raw, "current_ratio"), "quick_ratio": _num(raw, "quick_ratio"),
                "eps_cny": _num(raw, "eps"), "bps_cny": _num(raw, "bps"),
                "operating_cash_flow_per_share_cny": _num(raw, "ocfps"), "revenue_yoy_pct": _num(raw, "or_yoy"),
                "net_profit_yoy_pct": _num(raw, "netprofit_yoy"), "deducted_net_profit_yoy_pct": _num(raw, "dt_netprofit_yoy"),
            }
            row = {**common, **values}
        else:
            common.update({
                "report_type": _text(raw, "report_type", "1"), "update_flag": _text(raw, "update_flag", "0"),
                "f_ann_date": parse_date(raw.get("f_ann_date")), "comp_type": _text(raw, "comp_type") or None,
            })
            if dataset == "income_statement":
                values = {"total_revenue_cny": _num(raw, "total_revenue"), "revenue_cny": _num(raw, "revenue"), "operating_profit_cny": _num(raw, "operate_profit"), "total_profit_cny": _num(raw, "total_profit"), "net_income_cny": _num(raw, "n_income"), "net_income_attributable_cny": _num(raw, "n_income_attr_p"), "basic_eps_cny": _num(raw, "basic_eps")}
            elif dataset == "balance_sheet":
                values = {"total_assets_cny": _num(raw, "total_assets"), "total_liabilities_cny": _num(raw, "total_liab"), "total_equity_cny": _num(raw, "total_hldr_eqy_exc_min_int"), "monetary_funds_cny": _num(raw, "money_cap"), "accounts_receivable_cny": _num(raw, "accounts_receiv"), "inventories_cny": _num(raw, "inventories"), "fixed_assets_cny": _num(raw, "fix_assets")}
            elif dataset == "cash_flow":
                values = {"operating_cash_flow_cny": _num(raw, "n_cashflow_act"), "investing_cash_flow_cny": _num(raw, "n_cashflow_inv_act"), "financing_cash_flow_cny": _num(raw, "n_cash_flows_fnc_act"), "net_cash_increase_cny": _num(raw, "n_incr_cash_cash_equ")}
            else:
                raise ValueError(dataset)
            row = {**common, **values}
        row.update({"source": self.provider, "available_at": _available_at(ann_date), "raw_payload": raw})
        identity = {k: (str(v) if isinstance(v, Decimal) else v.isoformat() if isinstance(v, date) else v) for k, v in row.items() if k not in {"source", "available_at"}}
        row["source_hash"] = source_hash(identity)
        return row
