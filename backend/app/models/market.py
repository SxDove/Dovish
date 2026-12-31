"""PostgreSQL market facts: stocks, ETFs, indices, factors and daily basics."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, SourceProvenanceMixin


class DailyPrice(SourceProvenanceMixin, Base):
    """Normalized A-share daily OHLCV. Units are CNY and shares."""

    __tablename__ = "daily_price"
    __table_args__ = (Index("ix_daily_price_trade_date", "trade_date"),)

    ts_code: Mapped[str] = mapped_column(String(24), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    open_price_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    high_price_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    low_price_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    close_price_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    prev_close_price_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    price_change_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    price_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    volume_shares: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    amount_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))


class EtfDaily(SourceProvenanceMixin, Base):
    """Unadjusted exchange-traded fund and LOF daily OHLCV in CNY and shares."""

    __tablename__ = "etf_daily"
    __table_args__ = (Index("ix_etf_daily_trade_date", "trade_date"),)

    ts_code: Mapped[str] = mapped_column(String(24), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    open_price_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    high_price_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    low_price_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    close_price_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    prev_close_price_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    price_change_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    price_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    volume_shares: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    amount_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))


class AdjustmentFactor(SourceProvenanceMixin, Base):
    """Tushare adj_factor; consumers derive forward/backward adjusted prices."""

    __tablename__ = "adj_factor"
    __table_args__ = (Index("ix_adj_factor_trade_date", "trade_date"),)

    ts_code: Mapped[str] = mapped_column(String(24), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    adjustment_factor: Mapped[Decimal | None] = mapped_column(Numeric(24, 8))


class DailyBasic(SourceProvenanceMixin, Base):
    """Daily valuation, turnover and share-capital facts."""

    __tablename__ = "daily_basic"
    __table_args__ = (Index("ix_daily_basic_trade_date", "trade_date"),)

    ts_code: Mapped[str] = mapped_column(String(24), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    close_price_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    turnover_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    free_float_turnover_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    volume_ratio: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    pe_ratio: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    pe_ttm_ratio: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    pb_ratio: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    ps_ratio: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    ps_ttm_ratio: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    dividend_yield_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    dividend_yield_ttm_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    total_shares: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    float_shares: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    free_float_shares: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    total_market_cap_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    circulating_market_cap_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))


class IndexDaily(SourceProvenanceMixin, Base):
    """Index OHLC in index points (currently selected benchmark: 932535.CSI)."""

    __tablename__ = "index_daily"
    __table_args__ = (Index("ix_index_daily_trade_date", "trade_date"),)

    ts_code: Mapped[str] = mapped_column(String(24), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    open_points: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    high_points: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    low_points: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    close_points: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    prev_close_points: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    change_points: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    price_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    volume_shares: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    amount_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
