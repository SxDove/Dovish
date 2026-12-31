"""Versioned read-only HTTP API over cloud PostgreSQL repositories."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.data_queries import DataQueryService

router = APIRouter(prefix="/api/v1", tags=["database-query"])


def _service(db: Session = Depends(get_db)) -> DataQueryService:
    return DataQueryService(db)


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
