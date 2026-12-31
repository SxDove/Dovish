"""Deprecated CANSLIM URLs retained as thin adapters to the formal PG service."""
from __future__ import annotations

from datetime import date, datetime
from fastapi import APIRouter

from app.db.session import SessionLocal
from app.repositories.market_reader import SqlMarketRepository
from app.services.screening.canslim import CanslimScreeningService

router = APIRouter(prefix="/api/canslim", tags=["canslim-compat"])


def _screen(date_value: str | None = None) -> dict:
    chosen = None
    if date_value:
        for fmt in ("%Y%m%d", "%Y-%m-%d"):
            try:
                chosen = datetime.strptime(date_value, fmt).date(); break
            except ValueError:
                continue
    with SessionLocal() as session:
        return CanslimScreeningService(session).screen(trade_date=chosen, min_score=5)


@router.get("/screen")
def get_canslim_screen(force: bool = False, date: str | None = None):
    return _screen(date)


@router.get("/progress")
def get_scan_progress():
    return {"step": "done", "pct": 100, "message": "同步计算完成", "running": False, "source": "postgresql"}


@router.get("/status")
def get_scan_status():
    return {"busy": False, "done": True, "error": None, "progress": {"step": "done", "pct": 100, "message": "同步计算完成"}, "source": "postgresql"}


@router.get("/sectors")
def get_sector_rankings():
    meta = _screen().get("meta", {})
    return {"rankings": meta.get("sector_rankings", {}), "top_sectors": meta.get("top_sectors", []), "source": "postgresql"}


@router.get("/dates")
def get_cache_dates():
    with SessionLocal() as session:
        dates = sorted(SqlMarketRepository(session).existing_trade_dates("daily_price", date(2025, 1, 1), date.today()), reverse=True)[:15]
    return {"dates": [{"date": item.strftime("%Y%m%d"), "cached_at": item.isoformat(), "elapsed": 0, "count": None, "total": None} for item in dates], "source": "postgresql"}


@router.get("/lookup")
def lookup_stock(code: str):
    normalized = code.strip().upper()
    if "." not in normalized:
        normalized = normalized + (".SH" if normalized.startswith(("6", "9")) else ".SZ")
    result = _screen()
    for stock in result.get("stocks_all", []):
        if stock.get("ts_code") == normalized:
            return {"found": True, "stock": stock, "meta": result["meta"], "cache_date": result["meta"].get("trade_date")}
    return {"found": False, "code": code, "msg": "该股票未通过当前 CANSLIM 财务与过滤门控"}


@router.post("/refresh")
def refresh_canslim():
    result = _screen()
    return {"message": "同步完成", "elapsed": result["meta"].get("elapsed"), "stocks_count": len(result.get("stocks", [])), "source": "postgresql"}
