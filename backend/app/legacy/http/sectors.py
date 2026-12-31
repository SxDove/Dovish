"""Deprecated sector URL forwarded to the PostgreSQL-backed service."""
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.screening.etf import EtfScreeningService

router = APIRouter(prefix="/api/sectors", tags=["sectors"])


@router.get("/overview")
def sector_overview(trade_date: date | None = None, force: bool = False, db: Session = Depends(get_db)):
    """Compatibility adapter; ``force`` is accepted for old clients and ignored."""
    return EtfScreeningService(db).overview(trade_date=trade_date)
