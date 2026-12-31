"""Trend-stock list use case backed by PostgreSQL CANSLIM scores."""
from __future__ import annotations

from datetime import date
from sqlalchemy.orm import Session

from app.services.screening.canslim import CanslimScreeningService


class TrendScreeningService:
    def __init__(self, session: Session):
        self.canslim = CanslimScreeningService(session)

    def get_stocks(self, trade_date: date | None = None, min_score: int = 3) -> dict:
        result = self.canslim.screen(trade_date=trade_date, min_score=5)
        stocks = [item for item in result.get("stocks_all", []) if item["score"] >= min_score]
        stocks.sort(key=lambda item: item["score"], reverse=True)
        return {"stocks": stocks, "meta": {"total": len(stocks), "date": result.get("meta", {}).get("trade_date", ""), "source": "postgresql", "canslim_meta": result.get("meta", {})}}
