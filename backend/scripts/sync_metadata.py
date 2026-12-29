"""Synchronize Tushare reference metadata into PostgreSQL.

Examples:
    python scripts/sync_metadata.py
    python scripts/sync_metadata.py --datasets trade_calendar --start 2026-01-01 --end 2027-12-31
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import sys

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.db.session import SessionLocal  # noqa: E402
from app.repositories.metadata_reader import SqlMetadataRepository  # noqa: E402
from app.services.ingestion.metadata import MetadataIngestionService  # noqa: E402


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {value}") from exc


def main() -> int:
    today = date.today()
    default_start = date(today.year, 1, 1)
    default_end = date(today.year + 1, 12, 31)
    parser = argparse.ArgumentParser(description="Sync Tushare metadata into PostgreSQL")
    parser.add_argument("--datasets", default="instruments,trade_calendar", help="comma-separated datasets")
    parser.add_argument("--start", type=parse_date, default=default_start, help="calendar start YYYY-MM-DD")
    parser.add_argument("--end", type=parse_date, default=default_end, help="calendar end YYYY-MM-DD")
    parser.add_argument("--exchanges", default="SSE", help="comma-separated exchange codes for trade_calendar")
    parser.add_argument("--summary-only", action="store_true", help="only print current database counts")
    args = parser.parse_args()

    service = MetadataIngestionService()
    if not args.summary_only:
        requested = [name.strip() for name in args.datasets.split(",") if name.strip()]
        unknown = set(requested) - {"instruments", "trade_calendar"}
        if unknown:
            parser.error(f"unsupported datasets: {sorted(unknown)}")
        if "instruments" in requested:
            outcome = service.sync_instruments()
            print(
                f"{outcome.dataset}: fetched={outcome.rows_fetched} written={outcome.rows_written} "
                f"chunks={outcome.chunks} run_id={outcome.run_id}"
            )
        if "trade_calendar" in requested:
            exchanges = [item.strip().upper() for item in args.exchanges.split(",") if item.strip()]
            outcome = service.sync_trade_calendar(args.start, args.end, exchanges)
            print(
                f"{outcome.dataset}: fetched={outcome.rows_fetched} written={outcome.rows_written} "
                f"chunks={outcome.chunks} run_id={outcome.run_id}"
            )

    with SessionLocal() as session:
        repository = SqlMetadataRepository(session)
        print("instrument_total:", repository.count_instruments())
        for asset_type in ("stock", "fund", "index"):
            print(f"instrument_{asset_type}:", repository.count_instruments(asset_type))
        open_days = repository.get_trade_days(args.start, args.end, "SSE", open_only=True)
        print("sse_trade_days_in_requested_window:", len(open_days))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
