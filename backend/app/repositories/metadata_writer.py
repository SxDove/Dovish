"""Write-side PostgreSQL repository for reference metadata.

Only SQL upserts live here. Provider calls belong to data_sources, and
transactional orchestration belongs to services.ingestion.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable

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
