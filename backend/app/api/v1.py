"""Versioned read-only HTTP API over cloud PostgreSQL repositories."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.data_queries import DataQueryService
from app.services.market_calendar import MarketCalendarService
from app.services.screening.canslim import CanslimScreeningService
from app.services.screening.etf import EtfScreeningService
from app.services.screening.smallcap import SmallcapScreeningService
from app.services.screening.trend import TrendScreeningService

router = APIRouter(prefix="/api/v1", tags=["database-query"])


def _service(db: Session = Depends(get_db)) -> DataQueryService:
    return DataQueryService(db)


def _smallcap_service(db: Session = Depends(get_db)) -> SmallcapScreeningService:
    return SmallcapScreeningService(db)


def _canslim_service(db: Session = Depends(get_db)) -> CanslimScreeningService:
    return CanslimScreeningService(db)


def _trend_service(db: Session = Depends(get_db)) -> TrendScreeningService:
    return TrendScreeningService(db)


def _calendar_service(db: Session = Depends(get_db)) -> MarketCalendarService:
    return MarketCalendarService(db)


def _etf_service(db: Session = Depends(get_db)) -> EtfScreeningService:
    return EtfScreeningService(db)


@router.get("/instruments")
def list_instruments(asset_type: str | None = None, exchange: str | None = None, list_status: str | None = None, limit: int = Query(100, ge=1, le=1000), service: DataQueryService = Depends(_service)):
    items = service.list_instruments(asset_type, exchange, list_status, limit)
    return {"count": len(items), "items": items, "source": "postgresql"}


@router.get("/instruments/{ts_code}")
def get_instrument(ts_code: str, service: DataQueryService = Depends(_service)):
    item = service.get_instrument(ts_code)
    if item is None:
        raise HTTPException(404, f"instrument not found: {ts_code}")
    return item


@router.get("/market/prices/{ts_code}")
def get_prices(ts_code: str, start_date: date = Query(default_factory=lambda: date.today() - timedelta(days=365)), end_date: date = Query(default_factory=date.today), adjust: Literal["none", "qfq", "hfq"] = "none", as_of: datetime | None = None, service: DataQueryService = Depends(_service)):
    if start_date > end_date:
        raise HTTPException(422, "start_date must not be after end_date")
    items = service.get_prices(ts_code, start_date, end_date, adjust, as_of)
    return {"ts_code": ts_code.upper(), "adjust": adjust, "count": len(items), "items": items, "source": "postgresql"}


@router.get("/market/valuation/{ts_code}")
def get_valuation(ts_code: str, start_date: date = Query(default_factory=lambda: date.today() - timedelta(days=365)), end_date: date = Query(default_factory=date.today), as_of: datetime | None = None, service: DataQueryService = Depends(_service)):
    if start_date > end_date:
        raise HTTPException(422, "start_date must not be after end_date")
    items = service.get_daily_basics(ts_code, start_date, end_date, as_of)
    return {"ts_code": ts_code.upper(), "count": len(items), "items": items, "source": "postgresql"}


@router.get("/financial/{ts_code}/{statement}")
def get_financial(ts_code: str, statement: Literal["income", "balance", "cash", "indicator"], start_date: date = Query(default_factory=lambda: date.today().replace(year=date.today().year - 3)), end_date: date = Query(default_factory=date.today), as_of: datetime | None = None, service: DataQueryService = Depends(_service)):
    if start_date > end_date:
        raise HTTPException(422, "start_date must not be after end_date")
    items = service.get_financial(statement, ts_code, start_date, end_date, as_of)
    return {"ts_code": ts_code.upper(), "statement": statement, "count": len(items), "items": items, "source": "postgresql"}


@router.get("/screen/smallcap")
def screen_smallcap(
    trade_date: date | None = None,
    mv_min: float = Query(10.0, ge=0, le=10000),
    mv_max: float = Query(100.0, gt=0, le=100000),
    price_max: float = Query(10.0, gt=0, le=100000),
    revenue_min: float = Query(1.0, ge=0, le=100000),
    max_fetch: int = Query(600, ge=1, le=6000),
    exclude_st: bool = True,
    min_list_days: int = Query(365, ge=0),
    min_bars_ratio: float = Query(0.9, ge=0, le=1),
    service: SmallcapScreeningService = Depends(_smallcap_service),
):
    """Run deterministic small-cap screening from cloud PostgreSQL only."""
    if mv_min > mv_max:
        raise HTTPException(422, "mv_min must not exceed mv_max")
    return service.screen(
        trade_date=trade_date, mv_min=mv_min, mv_max=mv_max, price_max=price_max,
        revenue_min=revenue_min, max_fetch=max_fetch, exclude_st=exclude_st,
        min_list_days=min_list_days, min_bars_ratio=min_bars_ratio,
    )


@router.get("/screen/canslim")
def screen_canslim(trade_date: date | None = None, min_score: int = Query(5, ge=0, le=8), service: CanslimScreeningService = Depends(_canslim_service)):
    """Run CANSLIM over PostgreSQL; M uses 932535.CSI equal-weight MA10 only."""
    return service.screen(trade_date=trade_date, min_score=min_score)


@router.get("/screen/canslim/dates")
def canslim_dates(limit: int = Query(15, ge=1, le=100), service: CanslimScreeningService = Depends(_canslim_service)):
    """Return recent database trade dates available to the CANSLIM page."""
    return service.available_dates(limit=limit)


@router.get("/screen/canslim/sectors")
def canslim_sectors(trade_date: date | None = None, service: CanslimScreeningService = Depends(_canslim_service)):
    """Return industry strength rankings from the PostgreSQL CANSLIM scan."""
    return service.sector_rankings(trade_date=trade_date)


@router.get("/screen/canslim/lookup/{code}")
def canslim_lookup(code: str, trade_date: date | None = None, service: CanslimScreeningService = Depends(_canslim_service)):
    """Look up one stock in the PostgreSQL CANSLIM scan result."""
    return service.lookup(code, trade_date=trade_date)


@router.get("/screen/trend/stocks")
def screen_trend_stocks(trade_date: date | None = None, min_score: int = Query(3, ge=0, le=8), service: TrendScreeningService = Depends(_trend_service)):
    return service.get_stocks(trade_date=trade_date, min_score=min_score)


@router.get("/screen/trend/analysis/{code}")
def screen_trend_analysis(code: str, trade_date: date | None = None, service: TrendScreeningService = Depends(_trend_service)):
    return service.analyze(code, trade_date)


@router.get("/screen/trend/sector-pool")
def screen_trend_sector_pool(trade_date: date | None = None, service: TrendScreeningService = Depends(_trend_service)):
    return service.get_sector_pool(trade_date)


@router.get("/sectors/overview")
def etf_overview(trade_date: date | None = None, service: EtfScreeningService = Depends(_etf_service)):
    """Return the 66-fund ETF/LOF overview, calculated from cloud PostgreSQL only."""
    return service.overview(trade_date=trade_date)


@router.get("/market-calendar")
def market_calendar(month: str = "", force: bool = False, service: MarketCalendarService = Depends(_calendar_service)):
    return service.get_month(month, force)


@router.get("/market-calendar/weekly-effect")
def weekly_effect(years: int = 5, months: int = 0, index: str = "000001.SH", force: bool = False, service: MarketCalendarService = Depends(_calendar_service)):
    return service.weekly_effect(years, months, index, force)
