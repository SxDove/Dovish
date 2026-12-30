"""Metadata ingestion use cases: collect, audit, and write in one flow."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Iterable

from app.data_sources.tushare.metadata import MetadataBatch, TushareMetadataSource
from app.db.session import SessionLocal
from app.models.metadata import IngestionRun
from app.repositories.metadata_writer import SqlMetadataWriter


@dataclass(frozen=True)
class IngestionOutcome:
    run_id: int
    dataset: str
    rows_fetched: int
    rows_written: int
    chunks: int
    finished_at: datetime


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MetadataIngestionService:
    """Coordinate the source layer, SQL writer, and ingestion audit trail."""

    def __init__(
        self,
        source: TushareMetadataSource | None = None,
        session_factory=SessionLocal,
    ):
        self.source = source or TushareMetadataSource()
        self.session_factory = session_factory

    def _start_run(self, dataset: str, provider: str, params: dict) -> int:
        with self.session_factory.begin() as session:
            run = IngestionRun(
                dataset=dataset,
                provider=provider,
                status="running",
                started_at=_utcnow(),
                request_params=params,
            )
            session.add(run)
            session.flush()
            return int(run.id)

    def _finish_run(
        self,
        run_id: int,
        status: str,
        rows_fetched: int = 0,
        rows_written: int = 0,
        error_message: str | None = None,
    ) -> datetime:
        finished_at = _utcnow()
        with self.session_factory.begin() as session:
            run = session.get(IngestionRun, run_id)
            if run is None:
                raise RuntimeError(f"ingestion_run {run_id} disappeared")
            run.status = status
            run.finished_at = finished_at
            run.rows_fetched = rows_fetched
            run.rows_written = rows_written
            run.error_message = error_message[:4000] if error_message else None
        return finished_at

    def _persist_instruments(self, batch: MetadataBatch, run_id: int) -> IngestionOutcome:
        with self.session_factory.begin() as session:
            result = SqlMetadataWriter(session).upsert_instruments(batch.records)
        finished_at = self._finish_run(run_id, "success", len(batch.records), result.written)
        return IngestionOutcome(
            run_id=run_id,
            dataset=batch.dataset,
            rows_fetched=len(batch.records),
            rows_written=result.written,
            chunks=result.chunks,
            finished_at=finished_at,
        )

    def sync_instruments(self) -> IngestionOutcome:
        run_id = self._start_run(
            "instruments",
            self.source.provider,
            {
                "stock_statuses": ["L", "D", "P"],
                "fund_markets": ["E"],
                "index_markets": ["SSE", "SZSE", "BSE", "CSI", "CNI", "SW"],
            },
        )
        try:
            batch = self.source.fetch_instruments()
            return self._persist_instruments(batch, run_id)
        except Exception as exc:
            self._finish_run(run_id, "failed", error_message=f"{type(exc).__name__}: {exc}")
            raise

    def sync_trade_calendar(
        self,
        start_date: date,
        end_date: date,
        exchanges: Iterable[str] = ("SSE",),
    ) -> IngestionOutcome:
        exchange_list = list(exchanges)
        run_id = self._start_run(
            "trade_calendar",
            self.source.provider,
            {
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "exchanges": exchange_list,
            },
        )
        try:
            batch = self.source.fetch_trade_calendar(start_date, end_date, exchange_list)
            with self.session_factory.begin() as session:
                result = SqlMetadataWriter(session).upsert_trade_calendar(batch.records)
            finished_at = self._finish_run(run_id, "success", len(batch.records), result.written)
            return IngestionOutcome(
                run_id=run_id,
                dataset=batch.dataset,
                rows_fetched=len(batch.records),
                rows_written=result.written,
                chunks=result.chunks,
                finished_at=finished_at,
            )
        except Exception as exc:
            self._finish_run(run_id, "failed", error_message=f"{type(exc).__name__}: {exc}")
            raise
