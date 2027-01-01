"""Read-side SQL queries for market facts, with optional as_of filtering."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.market import AdjustmentFactor, DailyBasic, DailyPrice, EtfDaily, IndexDaily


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

    def get_daily_basics_by_date(self, trade_date: date, as_of: datetime | None = None) -> list[DailyBasic]:
        stmt = select(DailyBasic).where(DailyBasic.trade_date == trade_date)
        if as_of is not None:
            stmt = stmt.where(DailyBasic.available_at <= as_of)
        return list(self.session.scalars(stmt.order_by(DailyBasic.ts_code)))

    def get_daily_prices_for_codes(self, codes: list[str], start_date: date, end_date: date, as_of: datetime | None = None) -> list[DailyPrice]:
        if not codes:
            return []
        stmt = select(DailyPrice).where(DailyPrice.ts_code.in_([item.upper() for item in codes]), DailyPrice.trade_date >= start_date, DailyPrice.trade_date <= end_date)
        if as_of is not None:
            stmt = stmt.where(DailyPrice.available_at <= as_of)
        return list(self.session.scalars(stmt.order_by(DailyPrice.ts_code, DailyPrice.trade_date)))

    def get_latest_trade_date(self, dataset: str = "daily_basic", end_date: date | None = None) -> date | None:
        model = {"daily_price": DailyPrice, "adj_factor": AdjustmentFactor, "daily_basic": DailyBasic, "index_daily": IndexDaily, "etf_daily": EtfDaily}.get(dataset)
        if model is None:
            raise ValueError(f"unknown market dataset: {dataset}")
        stmt = select(func.max(model.trade_date))
        if end_date is not None:
            stmt = stmt.where(model.trade_date <= end_date)
        return self.session.execute(stmt).scalar_one_or_none()

    def get_index_daily(self, ts_code: str, start_date: date, end_date: date, as_of: datetime | None = None) -> list[IndexDaily]:
        stmt = select(IndexDaily).where(IndexDaily.ts_code == ts_code.upper(), IndexDaily.trade_date >= start_date, IndexDaily.trade_date <= end_date)
        if as_of is not None:
            stmt = stmt.where(IndexDaily.available_at <= as_of)
        return list(self.session.scalars(stmt.order_by(IndexDaily.trade_date)))

    def get_etf_daily(self, ts_code: str, start_date: date, end_date: date, as_of: datetime | None = None) -> list[EtfDaily]:
        stmt = select(EtfDaily).where(EtfDaily.ts_code == ts_code.upper(), EtfDaily.trade_date >= start_date, EtfDaily.trade_date <= end_date)
        if as_of is not None:
            stmt = stmt.where(EtfDaily.available_at <= as_of)
        return list(self.session.scalars(stmt.order_by(EtfDaily.trade_date)))

    def get_etf_daily_for_codes(self, codes: list[str], start_date: date, end_date: date, as_of: datetime | None = None) -> list[EtfDaily]:
        if not codes:
            return []
        stmt = select(EtfDaily).where(EtfDaily.ts_code.in_([item.upper() for item in codes]), EtfDaily.trade_date >= start_date, EtfDaily.trade_date <= end_date)
        if as_of is not None:
            stmt = stmt.where(EtfDaily.available_at <= as_of)
        return list(self.session.scalars(stmt.order_by(EtfDaily.ts_code, EtfDaily.trade_date)))

    def get_etf_ohlc_series_for_codes(self, codes: list[str], start_date: date, end_date: date, as_of: datetime | None = None) -> list:
        """Project only chart columns to keep the overview payload small over the SQL tunnel."""
        if not codes:
            return []
        stmt = select(
            EtfDaily.ts_code, EtfDaily.trade_date, EtfDaily.open_price_cny, EtfDaily.high_price_cny,
            EtfDaily.low_price_cny, EtfDaily.close_price_cny,
        ).where(
            EtfDaily.ts_code.in_([item.upper() for item in codes]), EtfDaily.trade_date >= start_date, EtfDaily.trade_date <= end_date,
            EtfDaily.close_price_cny.is_not(None),
        ).order_by(EtfDaily.ts_code, EtfDaily.trade_date)
        if as_of is not None:
            stmt = stmt.where(EtfDaily.available_at <= as_of)
        return list(self.session.execute(stmt))

    def get_close_snapshots(self, trade_dates: list[date]) -> list:
        if not trade_dates:
            return []
        stmt = select(DailyPrice.ts_code, DailyPrice.trade_date, DailyPrice.close_price_cny, DailyPrice.price_change_pct, DailyPrice.volume_shares, DailyPrice.amount_cny).where(DailyPrice.trade_date.in_(trade_dates))
        return list(self.session.execute(stmt))

    def get_close_series_for_codes(self, codes: list[str], start_date: date, end_date: date) -> list:
        if not codes:
            return []
        stmt = select(DailyPrice.ts_code, DailyPrice.trade_date, DailyPrice.close_price_cny).where(DailyPrice.ts_code.in_(codes), DailyPrice.trade_date >= start_date, DailyPrice.trade_date <= end_date, DailyPrice.close_price_cny.is_not(None)).order_by(DailyPrice.ts_code, DailyPrice.trade_date)
        return list(self.session.execute(stmt))

    def get_ohlcv_series_for_codes(self, codes: list[str], start_date: date, end_date: date, as_of: datetime | None = None) -> list:
        if not codes:
            return []
        stmt = select(DailyPrice.ts_code, DailyPrice.trade_date, DailyPrice.open_price_cny, DailyPrice.high_price_cny, DailyPrice.low_price_cny, DailyPrice.close_price_cny, DailyPrice.volume_shares).where(DailyPrice.ts_code.in_(codes), DailyPrice.trade_date >= start_date, DailyPrice.trade_date <= end_date, DailyPrice.close_price_cny.is_not(None)).order_by(DailyPrice.ts_code, DailyPrice.trade_date)
        if as_of is not None:
            stmt = stmt.where(DailyPrice.available_at <= as_of)
        return list(self.session.execute(stmt))

    def get_adjusted_close_snapshots(self, trade_dates: list[date]) -> list:
        """Return (code, date, close * adjustment factor) for signal calculations."""
        if not trade_dates:
            return []
        adjusted_close = DailyPrice.close_price_cny * AdjustmentFactor.adjustment_factor
        stmt = select(DailyPrice.ts_code, DailyPrice.trade_date, adjusted_close).join(
            AdjustmentFactor,
            (AdjustmentFactor.ts_code == DailyPrice.ts_code) & (AdjustmentFactor.trade_date == DailyPrice.trade_date),
        ).where(
            DailyPrice.trade_date.in_(trade_dates),
            DailyPrice.close_price_cny.is_not(None),
            AdjustmentFactor.adjustment_factor.is_not(None),
        ).order_by(DailyPrice.trade_date, DailyPrice.ts_code)
        return list(self.session.execute(stmt))

    def get_adjusted_ohlc_for_codes(self, codes: list[str], start_date: date, end_date: date) -> list:
        """Return adjusted OHLC rows for selected backtest holdings."""
        if not codes:
            return []
        factor = AdjustmentFactor.adjustment_factor
        stmt = select(
            DailyPrice.ts_code,
            DailyPrice.trade_date,
            DailyPrice.open_price_cny * factor,
            DailyPrice.high_price_cny * factor,
            DailyPrice.low_price_cny * factor,
            DailyPrice.close_price_cny * factor,
            DailyPrice.volume_shares,
        ).join(
            AdjustmentFactor,
            (AdjustmentFactor.ts_code == DailyPrice.ts_code) & (AdjustmentFactor.trade_date == DailyPrice.trade_date),
        ).where(
            DailyPrice.ts_code.in_([item.upper() for item in codes]),
            DailyPrice.trade_date >= start_date,
            DailyPrice.trade_date <= end_date,
            DailyPrice.close_price_cny.is_not(None),
            factor.is_not(None),
        ).order_by(DailyPrice.ts_code, DailyPrice.trade_date)
        return list(self.session.execute(stmt))

    def get_trading_bars_for_codes(self, codes: list[str], start_date: date, end_date: date) -> list:
        """Return raw OHLCV, previous close, turnover and adj factor for script backtests.

        Cash accounting uses unadjusted prices.  The cumulative adjustment factor
        lets the strategy-facing data portal build pre/post-adjusted research
        series without changing the prices used to fill orders.
        """
        if not codes:
            return []
        stmt = select(
            DailyPrice.ts_code, DailyPrice.trade_date,
            DailyPrice.open_price_cny, DailyPrice.high_price_cny, DailyPrice.low_price_cny, DailyPrice.close_price_cny,
            DailyPrice.prev_close_price_cny, DailyPrice.volume_shares, DailyPrice.amount_cny,
            AdjustmentFactor.adjustment_factor,
        ).join(
            AdjustmentFactor,
            (AdjustmentFactor.ts_code == DailyPrice.ts_code) & (AdjustmentFactor.trade_date == DailyPrice.trade_date),
        ).where(
            DailyPrice.ts_code.in_([item.upper() for item in codes]),
            DailyPrice.trade_date >= start_date,
            DailyPrice.trade_date <= end_date,
            DailyPrice.close_price_cny.is_not(None),
        ).order_by(DailyPrice.ts_code, DailyPrice.trade_date)
        return list(self.session.execute(stmt))

    def existing_trade_dates(self, dataset: str, start_date: date, end_date: date) -> set[date]:
        model = {"daily_price": DailyPrice, "adj_factor": AdjustmentFactor, "daily_basic": DailyBasic}.get(dataset)
        if model is None:
            raise ValueError(f"unknown market dataset: {dataset}")
        stmt = select(model.trade_date).where(model.trade_date >= start_date, model.trade_date <= end_date).distinct()
        return set(self.session.scalars(stmt))

    def count_rows(self, dataset: str) -> int:
        model = {"daily_price": DailyPrice, "adj_factor": AdjustmentFactor, "daily_basic": DailyBasic, "index_daily": IndexDaily, "etf_daily": EtfDaily}.get(dataset)
        if model is None:
            raise ValueError(f"unknown market dataset: {dataset}")
        return int(self.session.execute(select(func.count()).select_from(model)).scalar_one())
