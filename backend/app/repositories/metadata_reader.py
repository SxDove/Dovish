"""Read-side PostgreSQL repository for reference metadata.

Callers receive ORM entities from explicit queries; this module never fetches
remote data or writes to the database.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.metadata import Instrument, TradeCalendar


class SqlMetadataRepository:
    """Read-side repository used by application services and tests."""

    def __init__(self, session: Session):
        self.session = session

    def get_instrument(self, ts_code: str) -> Instrument | None:
        return self.session.get(Instrument, ts_code.strip().upper())

    def list_instruments(
        self,
        asset_type: str | None = None,
        exchange: str | None = None,
        list_status: str | None = None,
        limit: int | None = None,
    ) -> list[Instrument]:
        statement = select(Instrument).order_by(Instrument.ts_code)
        if asset_type:
            statement = statement.where(Instrument.asset_type == asset_type)
        if exchange:
            statement = statement.where(Instrument.exchange == exchange.upper())
        if list_status:
            statement = statement.where(Instrument.list_status == list_status.upper())
        if limit is not None:
            statement = statement.limit(max(0, limit))
        return list(self.session.scalars(statement))

    def count_instruments(self, asset_type: str | None = None) -> int:
        statement = select(func.count()).select_from(Instrument)
        if asset_type:
            statement = statement.where(Instrument.asset_type == asset_type)
        return int(self.session.execute(statement).scalar_one())

    def is_trade_day(self, cal_date: date, exchange: str = "SSE") -> bool:
        statement = select(TradeCalendar.is_open).where(
            TradeCalendar.exchange == exchange.upper(),
            TradeCalendar.cal_date == cal_date,
        )
        return bool(self.session.execute(statement).scalar_one_or_none())

    def get_trade_days(
        self,
        start_date: date,
        end_date: date,
        exchange: str = "SSE",
        open_only: bool = True,
    ) -> list[TradeCalendar]:
        statement = (
            select(TradeCalendar)
            .where(
                TradeCalendar.exchange == exchange.upper(),
                TradeCalendar.cal_date >= start_date,
                TradeCalendar.cal_date <= end_date,
            )
            .order_by(TradeCalendar.cal_date)
        )
        if open_only:
            statement = statement.where(TradeCalendar.is_open.is_(True))
        return list(self.session.scalars(statement))
