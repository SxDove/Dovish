"""Provider-normalized financial statements and indicator snapshots."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Index, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, SourceProvenanceMixin


class FinancialStatementMixin(SourceProvenanceMixin):
    """Version key for statements: announcement + report type + update flag."""

    ts_code: Mapped[str] = mapped_column(String(24), primary_key=True)
    end_date: Mapped[date] = mapped_column(Date, primary_key=True)
    ann_date: Mapped[date] = mapped_column(Date, primary_key=True)
    report_type: Mapped[str] = mapped_column(String(8), primary_key=True)
    update_flag: Mapped[str] = mapped_column(String(8), primary_key=True)
    f_ann_date: Mapped[date | None] = mapped_column(Date)
    comp_type: Mapped[str | None] = mapped_column(String(16))
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class IncomeStatement(FinancialStatementMixin, Base):
    __tablename__ = "income_statement"
    __table_args__ = (Index("ix_income_statement_end_date", "end_date"),)

    total_revenue_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    revenue_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    operating_profit_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    total_profit_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    net_income_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    net_income_attributable_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    basic_eps_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))


class BalanceSheet(FinancialStatementMixin, Base):
    __tablename__ = "balance_sheet"
    __table_args__ = (Index("ix_balance_sheet_end_date", "end_date"),)

    total_assets_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    total_liabilities_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    total_equity_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    monetary_funds_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    accounts_receivable_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    inventories_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    fixed_assets_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))


class CashFlow(FinancialStatementMixin, Base):
    __tablename__ = "cash_flow"
    __table_args__ = (Index("ix_cash_flow_end_date", "end_date"),)

    operating_cash_flow_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    investing_cash_flow_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    financing_cash_flow_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))
    net_cash_increase_cny: Mapped[Decimal | None] = mapped_column(Numeric(28, 4))


class FinancialIndicator(SourceProvenanceMixin, Base):
    """Most-complete provider snapshot per stock/report/announcement date."""

    __tablename__ = "financial_indicator"
    __table_args__ = (Index("ix_financial_indicator_end_date", "end_date"),)

    ts_code: Mapped[str] = mapped_column(String(24), primary_key=True)
    end_date: Mapped[date] = mapped_column(Date, primary_key=True)
    ann_date: Mapped[date] = mapped_column(Date, primary_key=True)
    roe_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    roe_waa_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    roe_diluted_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    roa_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    gross_margin_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    net_margin_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    debt_to_assets_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    current_ratio: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    quick_ratio: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    eps_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    bps_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    operating_cash_flow_per_share_cny: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    revenue_yoy_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    net_profit_yoy_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    deducted_net_profit_yoy_pct: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
