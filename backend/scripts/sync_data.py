"""Incremental Tushare -> cloud PostgreSQL synchronization.

Examples (from backend/):
    python scripts/sync_data.py --summary-only
    python scripts/sync_data.py --datasets market --max-market-dates 3
    python scripts/sync_data.py --datasets etf
    python scripts/sync_data.py --datasets financial --max-financial-stocks 20
    python scripts/sync_data.py --datasets all
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
import sys
import time as time_module
from typing import Callable

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.db.session import SessionLocal  # noqa: E402
from app.repositories.financial_reader import SqlFinancialRepository  # noqa: E402
from app.repositories.industry_reader import SqlIndustryRepository  # noqa: E402
from app.repositories.market_reader import SqlMarketRepository  # noqa: E402
from app.repositories.metadata_reader import SqlMetadataRepository  # noqa: E402
from app.services.ingestion import (  # noqa: E402
    EQUAL_WEIGHT_INDEX_CODE, FINANCIAL_DATASETS, MARKET_DATASETS, EtfIngestionService, FinancialIngestionService, IndustryIngestionService, MarketIngestionService, MetadataIngestionService,
)

_GROUPS = {"metadata": ("instruments", "trade_calendar"), "industry": ("industry",), "market": MARKET_DATASETS, "benchmark": ("index_daily",), "etf": ("etf_daily",), "financial": FINANCIAL_DATASETS}


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {value}") from exc


def latest_completed_trade_date() -> date:
    local_now = datetime.now(timezone(timedelta(hours=8)))
    candidate = local_now.date() if local_now.time() >= time(16, 30) else local_now.date() - timedelta(days=1)
    with SessionLocal() as session:
        days = SqlMetadataRepository(session).get_trade_days(candidate - timedelta(days=15), candidate, "SSE", True)
    return days[-1].cal_date if days else candidate


def years_before(value: date, years: int) -> date:
    try:
        return value.replace(year=value.year - years)
    except ValueError:  # 29 February -> 28 February
        return value.replace(year=value.year - years, day=28)


def printer(dataset: str, every: int) -> Callable[[str], None]:
    state = {"count": 0, "last": time_module.monotonic()}

    def emit(message: str) -> None:
        state["count"] += 1
        now = time_module.monotonic()
        if state["count"] % every == 0 or now - state["last"] >= 5:
            print(message, flush=True)
            state["last"] = now

    return emit


def print_summary() -> None:
    with SessionLocal() as session:
        metadata = SqlMetadataRepository(session)
        market = SqlMarketRepository(session)
        financial = SqlFinancialRepository(session)
        print("instrument_total:", metadata.count_instruments())
        for asset_type in ("stock", "fund", "index"):
            print(f"instrument_{asset_type}:", metadata.count_instruments(asset_type))
        for dataset in MARKET_DATASETS:
            print(f"{dataset}_rows:", market.count_rows(dataset))
        print("index_daily_rows:", market.count_rows("index_daily"))
        print("etf_daily_rows:", market.count_rows("etf_daily"))
        for dataset in FINANCIAL_DATASETS:
            print(f"{dataset}_rows:", financial.count_rows(dataset))
        industry = SqlIndustryRepository(session)
        print("industry_classification_rows:", industry.count_classifications())
        print("industry_member_history_rows:", industry.count_members())


def main() -> int:
    default_end = latest_completed_trade_date()
    parser = argparse.ArgumentParser(description="Synchronize Tushare data into cloud PostgreSQL")
    parser.add_argument("--datasets", default="all", help="all or comma-separated groups/datasets")
    parser.add_argument("--start", type=parse_date, help="market start; default one year before end")
    parser.add_argument("--end", type=parse_date, default=default_end, help="market and financial end (default: latest completed trading date)")
    parser.add_argument("--financial-start", type=parse_date, help="financial report-period start; default three years before end")
    parser.add_argument("--refresh", action="store_true", help="refetch existing market dates / financial stocks (updates revisions)")
    parser.add_argument("--max-market-dates", type=int, help="limit missing dates per market dataset (smoke/resume)")
    parser.add_argument("--max-financial-stocks", type=int, help="limit missing stocks per financial dataset (smoke/resume)")
    parser.add_argument("--symbols", help="comma-separated financial ts_codes; overrides all active stocks")
    parser.add_argument("--workers", type=int, default=1, help="parallel provider fetches for financial datasets (default 1; try 4-8)")
    parser.add_argument("--market-workers", type=int, default=1, help="sync market datasets concurrently (1-3; shares one rate limiter)")
    parser.add_argument("--market-date-workers", type=int, default=1, help="concurrent trade-date fetches inside each market dataset")
    parser.add_argument("--market-batch-dates", type=int, default=1, help="commit market writes in batches of N trade dates; each batch is one resume checkpoint")
    parser.add_argument("--summary-only", action="store_true", help="print database counts without calling Tushare")
    args = parser.parse_args()

    if args.summary_only:
        print_summary()
        return 0
    requested: list[str] = []
    for token in (item.strip() for item in args.datasets.split(",") if item.strip()):
        if token == "all":
            requested.extend(["instruments", "trade_calendar", "industry", *MARKET_DATASETS, "index_daily", "etf_daily", *FINANCIAL_DATASETS])
        elif token in _GROUPS:
            requested.extend(_GROUPS[token])
        elif token in ("instruments", "trade_calendar", "industry", *MARKET_DATASETS, "index_daily", "etf_daily", *FINANCIAL_DATASETS):
            requested.append(token)
        else:
            parser.error(f"unsupported dataset: {token}")
    requested = list(dict.fromkeys(requested))
    market_start = args.start or args.end - timedelta(days=365)
    financial_start = args.financial_start or years_before(args.end, 3)
    symbols = [item.strip().upper() for item in args.symbols.split(",") if item.strip()] if args.symbols else None
    partial = False

    metadata_service = MetadataIngestionService()
    if "instruments" in requested:
        outcome = metadata_service.sync_instruments()
        print(f"instruments: fetched={outcome.rows_fetched} written={outcome.rows_written} chunks={outcome.chunks} run_id={outcome.run_id}")
    if "trade_calendar" in requested:
        today = date.today()
        calendar_start = date(today.year - 1, 1, 1)
        if args.start is not None:
            calendar_start = min(calendar_start, date(args.start.year, 1, 1))
        calendar_end = max(date(today.year + 1, 12, 31), date(args.end.year + 1, 12, 31))
        outcome = metadata_service.sync_trade_calendar(calendar_start, calendar_end, ["SSE"])
        print(f"trade_calendar: fetched={outcome.rows_fetched} written={outcome.rows_written} chunks={outcome.chunks} run_id={outcome.run_id}")

    if "industry" in requested:
        outcome = IndustryIngestionService().sync_all("SW2021")
        print(f"industry: status={outcome.status} fetched={outcome.rows_fetched} written={outcome.rows_written} failed={outcome.failed_partitions} run_id={outcome.run_id}")
        partial = partial or outcome.status != "success"

    market_service = MarketIngestionService()
    market_requested = [item for item in requested if item in MARKET_DATASETS]
    def sync_market_dataset(dataset: str):
        return market_service.sync_dataset(dataset, market_start, args.end, refresh=args.refresh, max_dates=args.max_market_dates, on_progress=printer(dataset, 10), workers=max(1, args.market_date_workers), commit_batch_dates=max(1, args.market_batch_dates))
    if market_requested and args.market_workers > 1 and len(market_requested) > 1:
        with ThreadPoolExecutor(max_workers=min(args.market_workers, len(market_requested)), thread_name_prefix="dovish-market") as pool:
            futures = [pool.submit(sync_market_dataset, dataset) for dataset in market_requested]
            for future in as_completed(futures):
                outcome = future.result()
                print(f"{outcome.dataset}: {market_start}..{args.end} fetched={outcome.rows_fetched} written={outcome.rows_written} chunks={outcome.chunks} run_id={outcome.run_id}", flush=True)
    else:
        for dataset in market_requested:
            outcome = sync_market_dataset(dataset)
            print(f"{dataset}: {market_start}..{args.end} fetched={outcome.rows_fetched} written={outcome.rows_written} chunks={outcome.chunks} run_id={outcome.run_id}")

    if "index_daily" in requested:
        for index_code in (EQUAL_WEIGHT_INDEX_CODE, "000001.SH"):
            outcome = market_service.sync_index_daily(index_code, market_start, args.end)
            print(f"index_daily {index_code}: {market_start}..{args.end} fetched={outcome.rows_fetched} written={outcome.rows_written} run_id={outcome.run_id}")

    if "etf_daily" in requested:
        outcome = EtfIngestionService().sync_etf_daily(market_start, args.end, on_progress=printer("etf_daily", 10))
        print(f"etf_daily: {market_start}..{args.end} status={outcome.status} fetched={outcome.rows_fetched} written={outcome.rows_written} failed={outcome.failed_partitions} run_id={outcome.run_id}")
        partial = partial or outcome.status != "success"

    financial_service = FinancialIngestionService()
    for dataset in (item for item in requested if item in FINANCIAL_DATASETS):
        outcome = financial_service.sync_dataset(dataset, financial_start, args.end, refresh=args.refresh, ts_codes=symbols, max_stocks=args.max_financial_stocks, on_progress=printer(dataset, 100), workers=max(1, args.workers))
        print(f"{dataset}: {financial_start}..{args.end} status={outcome.status} fetched={outcome.rows_fetched} written={outcome.rows_written} failed={outcome.failed_partitions} run_id={outcome.run_id}")
        partial = partial or outcome.status != "success"
    print("--- database summary ---")
    print_summary()
    return 1 if partial else 0


if __name__ == "__main__":
    raise SystemExit(main())
