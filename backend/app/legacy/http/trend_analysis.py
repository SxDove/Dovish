"""Deprecated trend URLs retained as thin PostgreSQL service adapters."""
from __future__ import annotations

from datetime import datetime
from fastapi import APIRouter, Query

from app.db.session import SessionLocal
from app.services.screening.trend import TrendScreeningService

router = APIRouter(prefix="/api/trend-analysis", tags=["trend-analysis-compat"])


def _date(value: str | None):
    if not value:
        return None
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


@router.get("/stocks")
def get_trend_stocks(date: str | None = None):
    with SessionLocal() as session:
        return TrendScreeningService(session).get_stocks(trade_date=_date(date), min_score=3)


@router.get("/analysis")
def get_trend_analysis(code: str = Query(..., description="6位股票代码"), date: str | None = None):
    with SessionLocal() as session:
        return TrendScreeningService(session).analyze(code, _date(date))


@router.get("/sector-pool")
def get_sector_pool(date: str | None = None, force: bool = False):
    with SessionLocal() as session:
        return TrendScreeningService(session).get_sector_pool(_date(date))
