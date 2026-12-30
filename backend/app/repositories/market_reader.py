"""Read-side SQL queries for market facts, with optional as_of filtering."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.market import AdjustmentFactor, DailyBasic, DailyPrice


class SqlMarketRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_daily_prices(self, ts_code: str, start_date: date, end_date: date, as_of: datetime | None = None) -> list[DailyPrice]:
        stmt = select(DailyPrice).where(DailyPrice.ts_code == ts_code.upper(), DailyPrice.trade_date >= start_date, DailyPrice.trade_date <= end_date)
        if as_of is not None:
            stmt = stmt.where(DailyPrice.available_at <= as_of)
        return list(self.session.scalars(stmt.order_by(DailyPrice.trade_date)))

    def get_adj_factors(self, ts_code: str, start_date: date, end_date: date, as_of: datetime | None = None) -> list[AdjustmentFactor]:
        stmt = select(AdjustmentFactor).where(AdjustmentFactor.ts_code == ts_code.upper(), AdjustmentFactor.trade_date >= start_date, AdjustmentFactor.trade_date <= end_date)
        if as_of is not None:
            stmt = stmt.where(AdjustmentFactor.available_at <= as_of)
        return list(self.session.scalars(stmt.order_by(AdjustmentFactor.trade_date)))

    def get_daily_basics(self, ts_code: str, start_date: date, end_date: date, as_of: datetime | None = None) -> list[DailyBasic]:
        stmt = select(DailyBasic).where(DailyBasic.ts_code == ts_code.upper(), DailyBasic.trade_date >= start_date, DailyBasic.trade_date <= end_date)
        if as_of is not None:
            stmt = stmt.where(DailyBasic.available_at <= as_of)
        return list(self.session.scalars(stmt.order_by(DailyBasic.trade_date)))

    def existing_trade_dates(self, dataset: str, start_date: date, end_date: date) -> set[date]:
        model = {"daily_price": DailyPrice, "adj_factor": AdjustmentFactor, "daily_basic": DailyBasic}.get(dataset)
        if model is None:
            raise ValueError(f"unknown market dataset: {dataset}")
        stmt = select(model.trade_date).where(model.trade_date >= start_date, model.trade_date <= end_date).distinct()
        return set(self.session.scalars(stmt))

    def count_rows(self, dataset: str) -> int:
        model = {"daily_price": DailyPrice, "adj_factor": AdjustmentFactor, "daily_basic": DailyBasic}.get(dataset)
        if model is None:
            raise ValueError(f"unknown market dataset: {dataset}")
        return int(self.session.execute(select(func.count()).select_from(model)).scalar_one())
