"""Deprecated calendar URLs forwarded to PostgreSQL-backed service."""
from fastapi import APIRouter

from app.db.session import SessionLocal
from app.services.market_calendar import MarketCalendarService

router = APIRouter(prefix="/api", tags=["market-calendar-compat"])


@router.get("/market-calendar")
def market_calendar(month: str = "", force: bool = False):
    with SessionLocal() as session:
        return MarketCalendarService(session).get_month(month, force)


@router.get("/market-calendar/weekly-effect")
def weekly_effect(years: int = 5, months: int = 0, index: str = "000001.SH", force: bool = False):
    with SessionLocal() as session:
        return MarketCalendarService(session).weekly_effect(years, months, index, force)
