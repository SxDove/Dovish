"""Ingestion use cases: provider fetch, normalized SQL persistence and audit."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Iterable

from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError

from app.data_sources.tushare.financial import TushareFinancialSource, latest_completed_report_period
from app.data_sources.tushare.industry import TushareIndustrySource
from app.data_sources.tushare.market import TushareMarketSource
from app.data_sources.tushare.metadata import MetadataBatch, TushareMetadataSource
from app.data_sources.tushare.normalization import fetched_now
from app.db.session import SessionLocal
from app.models.metadata import IngestionRun
from app.repositories._upsert import UpsertResult
from app.repositories.financial_reader import SqlFinancialRepository
from app.repositories.financial_writer import SqlFinancialWriter
from app.repositories.industry_writer import SqlIndustryWriter
from app.repositories.market_reader import SqlMarketRepository
from app.repositories.market_writer import SqlMarketWriter
from app.repositories.metadata_reader import SqlMetadataRepository
from app.repositories.metadata_writer import SqlMetadataWriter
from app.services.etf_catalog import ETF_POOL_CODES


@dataclass(frozen=True)
class IngestionOutcome:
    run_id: int
    dataset: str
    rows_fetched: int
    rows_written: int
    chunks: int
    finished_at: datetime
    status: str = "success"
    failed_partitions: int = 0


class IngestionService:
    provider = "tushare"

    def __init__(self, session_factory=SessionLocal):
        self.session_factory = session_factory

    def _start_run(self, dataset: str, params: dict) -> int:
        with self.session_factory.begin() as session:
            now = fetched_now()
            # A previous process may have been killed before its audit row was closed.
            session.execute(update(IngestionRun).where(IngestionRun.dataset == dataset, IngestionRun.status == "running").values(status="failed", finished_at=now, error_message="interrupted: superseded by a later run"))
            run = IngestionRun(dataset=dataset, provider=self.provider, status="running", started_at=now, request_params=params)
            session.add(run)
            session.flush()
            return int(run.id)

    def _finish_run(self, run_id: int, status: str, rows_fetched: int = 0, rows_written: int = 0, error_message: str | None = None) -> datetime:
        finished_at = fetched_now()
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


class MetadataIngestionService(IngestionService):
    def __init__(self, source: TushareMetadataSource | None = None, session_factory=SessionLocal):
        super().__init__(session_factory)
        self.source = source or TushareMetadataSource()

    def _persist_instruments(self, batch: MetadataBatch, run_id: int) -> IngestionOutcome:
        with self.session_factory.begin() as session:
            result = SqlMetadataWriter(session).upsert_instruments(batch.records)
        finished_at = self._finish_run(run_id, "success", len(batch.records), result.written)
        return IngestionOutcome(run_id, batch.dataset, len(batch.records), result.written, result.chunks, finished_at)

    def sync_instruments(self) -> IngestionOutcome:
        run_id = self._start_run("instruments", {"stock_statuses": ["L", "D", "P"], "fund_markets": ["E"], "index_markets": ["SSE", "SZSE", "BSE", "CSI", "CNI", "SW"]})
        try:
            return self._persist_instruments(self.source.fetch_instruments(), run_id)
        except Exception as exc:
            self._finish_run(run_id, "failed", error_message=f"{type(exc).__name__}: {exc}")
            raise

    def sync_trade_calendar(self, start_date: date, end_date: date, exchanges: Iterable[str] = ("SSE",)) -> IngestionOutcome:
        exchange_list = list(exchanges)
        run_id = self._start_run("trade_calendar", {"start_date": start_date.isoformat(), "end_date": end_date.isoformat(), "exchanges": exchange_list})
        try:
            batch = self.source.fetch_trade_calendar(start_date, end_date, exchange_list)
            with self.session_factory.begin() as session:
                result = SqlMetadataWriter(session).upsert_trade_calendar(batch.records)
            finished_at = self._finish_run(run_id, "success", len(batch.records), result.written)
            return IngestionOutcome(run_id, batch.dataset, len(batch.records), result.written, result.chunks, finished_at)
        except Exception as exc:
            self._finish_run(run_id, "failed", error_message=f"{type(exc).__name__}: {exc}")
            raise


MARKET_DATASETS = ("daily_price", "adj_factor", "daily_basic")
EQUAL_WEIGHT_INDEX_CODE = "932535.CSI"
_MARKET_FETCH = {"daily_price": "fetch_daily_price", "adj_factor": "fetch_adj_factor", "daily_basic": "fetch_daily_basic"}
_MARKET_WRITE = {"daily_price": "upsert_daily_prices", "adj_factor": "upsert_adj_factors", "daily_basic": "upsert_daily_basics"}


class MarketIngestionService(IngestionService):
    """Incremental by trade date. Each committed date is an atomic checkpoint."""

    def __init__(self, source: TushareMarketSource | None = None, session_factory=SessionLocal):
        super().__init__(session_factory)
        self.source = source or TushareMarketSource()

    def sync_dataset(
        self, dataset: str, start_date: date, end_date: date, *, refresh: bool = False,
        max_dates: int | None = None, on_progress: Callable[[str], None] | None = None, workers: int = 1,
        commit_batch_dates: int = 1,
    ) -> IngestionOutcome:
        if dataset not in MARKET_DATASETS:
            raise ValueError(f"unsupported market dataset: {dataset}")
        with self.session_factory() as session:
            calendar = SqlMetadataRepository(session)
            open_dates = [item.cal_date for item in calendar.get_trade_days(start_date, end_date, "SSE", True)]
            existing = set() if refresh else SqlMarketRepository(session).existing_trade_dates(dataset, start_date, end_date)
        pending = [item for item in open_dates if item not in existing]
        if max_dates is not None:
            pending = pending[:max(0, max_dates)]
        batch_dates = max(1, int(commit_batch_dates))
        run_id = self._start_run(dataset, {"start_date": start_date.isoformat(), "end_date": end_date.isoformat(), "refresh": refresh, "pending_dates": len(pending), "workers": workers, "commit_batch_dates": batch_dates})
        fetched = written = chunks = 0
        try:
            def fetch_one(trade_date: date):
                return trade_date, getattr(self.source, _MARKET_FETCH[dataset])(trade_date)

            if workers <= 1:
                results = map(fetch_one, pending)
            else:
                executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix=f"dovish-{dataset}")
                futures = [executor.submit(fetch_one, item) for item in pending]
                results = (future.result() for future in as_completed(futures))
                # The generator closes the executor only after every future was consumed.
                # On an exception, shutdown in finally below cancels queued dates.
            try:
                iterator = iter(results)
                buffered_rows: list[dict] = []
                buffered_dates: list[str] = []

                def flush_batch() -> None:
                    nonlocal fetched, written, chunks
                    if not buffered_rows:
                        return
                    with self.session_factory.begin() as session:
                        result: UpsertResult = getattr(SqlMarketWriter(session, chunk_size=2000), _MARKET_WRITE[dataset])(buffered_rows)
                    fetched += len(buffered_rows)
                    written += result.written
                    chunks += result.chunks
                    if on_progress:
                        date_label = buffered_dates[0] if len(buffered_dates) == 1 else f"{buffered_dates[0]}..{buffered_dates[-1]}"
                        on_progress(f"{dataset} {date_label}: dates={len(buffered_dates)} fetched={len(buffered_rows)} written={result.written}")
                    buffered_rows.clear()
                    buffered_dates.clear()

                while True:
                    try:
                        trade_date, batch = next(iterator)
                    except StopIteration:
                        break
                    buffered_rows.extend(batch.records)
                    buffered_dates.append(trade_date.isoformat())
                    if len(buffered_dates) >= batch_dates:
                        flush_batch()
                flush_batch()
            finally:
                if workers > 1:
                    executor.shutdown(wait=True, cancel_futures=True)
            finished_at = self._finish_run(run_id, "success", fetched, written)
            return IngestionOutcome(run_id, dataset, fetched, written, chunks, finished_at)
        except Exception as exc:
            self._finish_run(run_id, "failed", fetched, written, f"{type(exc).__name__}: {exc}")
            raise

    def sync_index_daily(self, ts_code: str, start_date: date, end_date: date) -> IngestionOutcome:
        params = {"ts_code": ts_code.upper(), "start_date": start_date.isoformat(), "end_date": end_date.isoformat()}
        run_id = self._start_run("index_daily", params)
        fetched = written = chunks = 0
        try:
            batch = self.source.fetch_index_daily(ts_code, start_date, end_date)
            with self.session_factory.begin() as session:
                result = SqlMarketWriter(session, chunk_size=2000).upsert_index_daily(batch.records)
            fetched, written, chunks = len(batch.records), result.written, result.chunks
            finished_at = self._finish_run(run_id, "success", fetched, written)
            return IngestionOutcome(run_id, "index_daily", fetched, written, chunks, finished_at)
        except Exception as exc:
            self._finish_run(run_id, "failed", fetched, written, f"{type(exc).__name__}: {exc}")
            raise


class EtfIngestionService(IngestionService):
    """Sync the curated ETF/LOF pool by fund code; every code commits independently."""

    def __init__(self, source: TushareMarketSource | None = None, session_factory=SessionLocal):
        super().__init__(session_factory)
        self.source = source or TushareMarketSource()

    def sync_etf_daily(
        self, start_date: date, end_date: date, *, ts_codes: Iterable[str] | None = None,
        on_progress: Callable[[str], None] | None = None,
    ) -> IngestionOutcome:
        source_codes = ETF_POOL_CODES if ts_codes is None else ts_codes
        codes = list(dict.fromkeys(code.strip().upper() for code in source_codes if code.strip()))
        run_id = self._start_run("etf_daily", {"start_date": start_date.isoformat(), "end_date": end_date.isoformat(), "requested_codes": len(codes)})
        fetched = written = chunks = failed = 0
        errors: list[str] = []
        try:
            for index, code in enumerate(codes, 1):
                try:
                    batch = self.source.fetch_etf_daily(code, start_date, end_date)
                except Exception as exc:
                    failed += 1
                    errors.append(f"{code}: {type(exc).__name__}: {str(exc)[:300]}")
                    continue
                if not batch.records:
                    failed += 1
                    errors.append(f"{code}: no fund_daily records in requested range")
                    continue
                with self.session_factory.begin() as session:
                    result = SqlMarketWriter(session).upsert_etf_daily(batch.records)
                fetched += len(batch.records)
                written += result.written
                chunks += result.chunks
                if on_progress:
                    on_progress(f"etf_daily [{index}/{len(codes)}] {code}: fetched={len(batch.records)} written={result.written}")
            status = "partial" if failed else "success"
            finished_at = self._finish_run(run_id, status, fetched, written, "\n".join(errors[:20]) or None)
            return IngestionOutcome(run_id, "etf_daily", fetched, written, chunks, finished_at, status, failed)
        except Exception as exc:
            self._finish_run(run_id, "failed", fetched, written, f"{type(exc).__name__}: {exc}")
            raise


class IndustryIngestionService(IngestionService):
    """Sync Shenwan 2021 L1 taxonomy and full current/historical membership intervals."""

    def __init__(self, source: TushareIndustrySource | None = None, session_factory=SessionLocal):
        super().__init__(session_factory)
        self.source = source or TushareIndustrySource()

    def sync_all(self, src_version: str = "SW2021") -> IngestionOutcome:
        run_id = self._start_run("industry", {"src_version": src_version, "level": "L1", "include_history": True})
        fetched = written = chunks = failed = 0
        errors: list[str] = []
        try:
            classifications = self.source.fetch_l1_classifications(src_version)
            with self.session_factory.begin() as session:
                result = SqlIndustryWriter(session).upsert_classifications(classifications)
            fetched += len(classifications)
            written += result.written
            chunks += result.chunks
            for l1_code in (row["index_code"] for row in classifications):
                for is_new in ("Y", "N"):
                    try:
                        members = self.source.fetch_l1_members(l1_code, is_new=is_new, src_version=src_version)
                        with self.session_factory.begin() as session:
                            result = SqlIndustryWriter(session).upsert_members(members)
                        fetched += len(members)
                        written += result.written
                        chunks += result.chunks
                    except Exception as exc:
                        failed += 1
                        errors.append(f"{l1_code}/{is_new}: {type(exc).__name__}: {str(exc)[:300]}")
            status = "partial" if failed else "success"
            finished_at = self._finish_run(run_id, status, fetched, written, "\n".join(errors[:20]) or None)
            return IngestionOutcome(run_id, "industry", fetched, written, chunks, finished_at, status, failed)
        except Exception as exc:
            self._finish_run(run_id, "failed", fetched, written, f"{type(exc).__name__}: {exc}")
            raise


FINANCIAL_DATASETS = ("income_statement", "balance_sheet", "cash_flow", "financial_indicator")
_FINANCIAL_WRITE = {
    "income_statement": "upsert_income_statements", "balance_sheet": "upsert_balance_sheets",
    "cash_flow": "upsert_cash_flows", "financial_indicator": "upsert_financial_indicators",
}


class FinancialIngestionService(IngestionService):
    """Per-stock sync with resume and periodic refresh for provider revisions."""

    def __init__(self, source: TushareFinancialSource | None = None, session_factory=SessionLocal):
        super().__init__(session_factory)
        self.source = source or TushareFinancialSource()

    def sync_dataset(
        self, dataset: str, start_date: date, end_date: date, *, refresh: bool = False,
        ts_codes: Iterable[str] | None = None, max_stocks: int | None = None,
        on_progress: Callable[[str], None] | None = None, workers: int = 1,
    ) -> IngestionOutcome:
        if dataset not in FINANCIAL_DATASETS:
            raise ValueError(f"unsupported financial dataset: {dataset}")
        with self.session_factory() as session:
            if ts_codes is None:
                codes = [item.ts_code for item in SqlMetadataRepository(session).list_instruments(asset_type="stock", list_status="L")]
            else:
                codes = sorted({code.strip().upper() for code in ts_codes if code.strip()})
            expected_period = latest_completed_report_period(end_date)
            existing_codes = set() if refresh else SqlFinancialRepository(session).synced_codes(dataset, start_date, expected_period)
        pending = [code for code in codes if code not in existing_codes]
        if max_stocks is not None:
            pending = pending[:max(0, max_stocks)]
        run_id = self._start_run(dataset, {"start_date": start_date.isoformat(), "end_date": end_date.isoformat(), "expected_period": expected_period.isoformat(), "refresh": refresh, "requested_stocks": len(codes), "pending_stocks": len(pending)})
        fetched = written = chunks = failed = 0
        errors: list[str] = []
        try:
            def safe_fetch(code: str):
                try:
                    return code, self.source.fetch(dataset, code, start_date, end_date), None
                except Exception as exc:
                    return code, None, exc

            def consume(index: int, ts_code: str, batch, fetch_error: Exception | None) -> None:
                nonlocal fetched, written, chunks, failed
                if fetch_error is not None:
                    message = str(fetch_error)
                    if any(token in message for token in ("没有接口", "权限", "积分", "必填参数", "频率超限")):
                        raise fetch_error
                    failed += 1
                    errors.append(f"{ts_code}: {type(fetch_error).__name__}: {message[:300]}")
                    return
                try:
                    with self.session_factory.begin() as session:
                        result: UpsertResult = getattr(SqlFinancialWriter(session), _FINANCIAL_WRITE[dataset])(batch.records)
                    fetched += len(batch.records)
                    written += result.written
                    chunks += result.chunks
                    if on_progress:
                        on_progress(f"{dataset} [{index}/{len(pending)}] {ts_code}: fetched={len(batch.records)} written={result.written}")
                except SQLAlchemyError:
                    raise
                except Exception as exc:
                    failed += 1
                    errors.append(f"{ts_code}: {type(exc).__name__}: {str(exc)[:300]}")

            if workers <= 1:
                for index, ts_code in enumerate(pending, 1):
                    consume(index, *safe_fetch(ts_code))
            else:
                with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="dovish-fin") as pool:
                    futures = [pool.submit(safe_fetch, code) for code in pending]
                    for index, future in enumerate(as_completed(futures), 1):
                        consume(index, *future.result())
            status = "partial" if failed else "success"
            finished_at = self._finish_run(run_id, status, fetched, written, "\n".join(errors[:20]) or None)
            return IngestionOutcome(run_id, dataset, fetched, written, chunks, finished_at, status, failed)
        except Exception as exc:
            self._finish_run(run_id, "failed", fetched, written, f"{type(exc).__name__}: {exc}")
            raise
