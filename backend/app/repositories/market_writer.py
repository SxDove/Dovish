"""Write-side repository for daily prices, adjustment factors and daily basics."""
from __future__ import annotations

from typing import Any, Iterable

from sqlalchemy.orm import Session

from app.models.market import AdjustmentFactor, DailyBasic, DailyPrice, EtfDaily, IndexDaily
from app.repositories._upsert import UpsertResult, upsert_rows


class SqlMarketWriter:
    def __init__(self, session: Session, chunk_size: int = 500):
        self.session = session
        self.chunk_size = chunk_size

    def upsert_daily_prices(self, rows: Iterable[dict[str, Any]]) -> UpsertResult:
        columns = ("open_price_cny", "high_price_cny", "low_price_cny", "close_price_cny", "prev_close_price_cny", "price_change_cny", "price_change_pct", "volume_shares", "amount_cny", "source", "source_hash", "available_at", "ingested_at", "updated_at")
        return upsert_rows(self.session, DailyPrice, rows, [DailyPrice.ts_code, DailyPrice.trade_date], columns, self.chunk_size)

    def upsert_etf_daily(self, rows: Iterable[dict[str, Any]]) -> UpsertResult:
        columns = ("open_price_cny", "high_price_cny", "low_price_cny", "close_price_cny", "prev_close_price_cny", "price_change_cny", "price_change_pct", "volume_shares", "amount_cny", "source", "source_hash", "available_at", "ingested_at", "updated_at")
        return upsert_rows(self.session, EtfDaily, rows, [EtfDaily.ts_code, EtfDaily.trade_date], columns, self.chunk_size)

    def upsert_adj_factors(self, rows: Iterable[dict[str, Any]]) -> UpsertResult:
        columns = ("adjustment_factor", "source", "source_hash", "available_at", "ingested_at", "updated_at")
        return upsert_rows(self.session, AdjustmentFactor, rows, [AdjustmentFactor.ts_code, AdjustmentFactor.trade_date], columns, self.chunk_size)

    def upsert_daily_basics(self, rows: Iterable[dict[str, Any]]) -> UpsertResult:
        columns = ("close_price_cny", "turnover_rate_pct", "free_float_turnover_rate_pct", "volume_ratio", "pe_ratio", "pe_ttm_ratio", "pb_ratio", "ps_ratio", "ps_ttm_ratio", "dividend_yield_pct", "dividend_yield_ttm_pct", "total_shares", "float_shares", "free_float_shares", "total_market_cap_cny", "circulating_market_cap_cny", "source", "source_hash", "available_at", "ingested_at", "updated_at")
        return upsert_rows(self.session, DailyBasic, rows, [DailyBasic.ts_code, DailyBasic.trade_date], columns, self.chunk_size)

    def upsert_index_daily(self, rows: Iterable[dict[str, Any]]) -> UpsertResult:
        columns = ("open_points", "high_points", "low_points", "close_points", "prev_close_points", "change_points", "price_change_pct", "volume_shares", "amount_cny", "source", "source_hash", "available_at", "ingested_at", "updated_at")
        return upsert_rows(self.session, IndexDaily, rows, [IndexDaily.ts_code, IndexDaily.trade_date], columns, self.chunk_size)
