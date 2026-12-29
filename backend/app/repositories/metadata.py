"""PostgreSQL persistence and read access for reference metadata."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Iterable

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.metadata import Instrument, TradeCalendar

UPSERT_CHUNK_SIZE = 500


@dataclass(frozen=True)
class UpsertResult:
    received: int
    written: int
    chunks: int


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SqlMetadataWriter:
    """Idempotent SQL writer. It knows nothing about Tushare HTTP calls."""

    def __init__(self, session: Session, chunk_size: int = UPSERT_CHUNK_SIZE):
        self.session = session
        self.chunk_size = chunk_size

    def upsert_instruments(self, rows: Iterable[dict[str, Any]]) -> UpsertResult:
        values = [dict(row) for row in rows]
        if not values:
            return UpsertResult(0, 0, 0)
        now = _utcnow()
        written = 0
        chunks = 0
        update_columns = (
            "symbol", "name", "asset_type", "exchange", "market", "industry",
            "list_status", "list_date", "delist_date", "source", "source_extra",
            "source_hash", "available_at", "ingested_at", "updated_at",
        )
        for offset in range(0, len(values), self.chunk_size):
            chunk = values[offset:offset + self.chunk_size]
            normalized = []
            for item in chunk:
                row = dict(item)
                row["ingested_at"] = row.get("ingested_at") or now
                row["updated_at"] = row.get("updated_at") or now
                normalized.append(row)
            statement = pg_insert(Instrument).values(normalized)
            statement = statement.on_conflict_do_update(
                index_elements=[Instrument.ts_code],
                set_={column: getattr(statement.excluded, column) for column in update_columns},
            )
            self.session.execute(statement)
            written += len(normalized)
            chunks += 1
        return UpsertResult(len(values), written, chunks)

    def upsert_trade_calendar(self, rows: Iterable[dict[str, Any]]) -> UpsertResult:
        values = [dict(row) for row in rows]
        if not values:
            return UpsertResult(0, 0, 0)
        now = _utcnow()
        written = 0
        chunks = 0
        update_columns = (
            "is_open", "pretrade_date", "source", "source_hash",
            "available_at", "ingested_at", "updated_at",
        )
        for offset in range(0, len(values), self.chunk_size):
            chunk = values[offset:offset + self.chunk_size]
            normalized = []
            for item in chunk:
                row = dict(item)
                row["ingested_at"] = row.get("ingested_at") or now
                row["updated_at"] = row.get("updated_at") or now
                normalized.append(row)
            statement = pg_insert(TradeCalendar).values(normalized)
            statement = statement.on_conflict_do_update(
                index_elements=[TradeCalendar.exchange, TradeCalendar.cal_date],
                set_={column: getattr(statement.excluded, column) for column in update_columns},
            )
            self.session.execute(statement)
            written += len(normalized)
            chunks += 1
        return UpsertResult(len(values), written, chunks)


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
