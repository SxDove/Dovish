"""Shared PostgreSQL INSERT ... ON CONFLICT helper for fact repositories."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class UpsertResult:
    received: int
    written: int
    chunks: int


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def upsert_rows(
    session: Session,
    model: type,
    rows: Iterable[dict[str, Any]],
    index_elements: list[Any],
    update_columns: tuple[str, ...],
    chunk_size: int = 500,
) -> UpsertResult:
    values = [dict(row) for row in rows]
    if not values:
        return UpsertResult(0, 0, 0)
    now = utcnow()
    written = chunks = 0
    for offset in range(0, len(values), chunk_size):
        normalized = []
        for item in values[offset:offset + chunk_size]:
            row = dict(item)
            if hasattr(model, "ingested_at"):
                row["ingested_at"] = row.get("ingested_at") or now
                row["updated_at"] = row.get("updated_at") or now
            normalized.append(row)
        statement = pg_insert(model).values(normalized)
        statement = statement.on_conflict_do_update(
            index_elements=index_elements,
            set_={column: getattr(statement.excluded, column) for column in update_columns},
        )
        session.execute(statement)
        written += len(normalized)
        chunks += 1
    return UpsertResult(len(values), written, chunks)
