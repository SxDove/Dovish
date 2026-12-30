"""Write-side repository for financial statements and indicators."""
from __future__ import annotations

from typing import Any, Iterable

from sqlalchemy.orm import Session

from app.models.financial import BalanceSheet, CashFlow, FinancialIndicator, IncomeStatement
from app.repositories._upsert import UpsertResult, upsert_rows

_STATEMENT_COLUMNS = {
    IncomeStatement: ("f_ann_date", "comp_type", "total_revenue_cny", "revenue_cny", "operating_profit_cny", "total_profit_cny", "net_income_cny", "net_income_attributable_cny", "basic_eps_cny"),
    BalanceSheet: ("f_ann_date", "comp_type", "total_assets_cny", "total_liabilities_cny", "total_equity_cny", "monetary_funds_cny", "accounts_receivable_cny", "inventories_cny", "fixed_assets_cny"),
    CashFlow: ("f_ann_date", "comp_type", "operating_cash_flow_cny", "investing_cash_flow_cny", "financing_cash_flow_cny", "net_cash_increase_cny"),
}
_PROVENANCE = ("raw_payload", "source", "source_hash", "available_at", "ingested_at", "updated_at")


class SqlFinancialWriter:
    def __init__(self, session: Session, chunk_size: int = 500):
        self.session = session
        self.chunk_size = chunk_size

    def _upsert_statement(self, model: type, rows: Iterable[dict[str, Any]]) -> UpsertResult:
        keys = [model.ts_code, model.end_date, model.ann_date, model.report_type, model.update_flag]
        return upsert_rows(self.session, model, rows, keys, _STATEMENT_COLUMNS[model] + _PROVENANCE, self.chunk_size)

    def upsert_income_statements(self, rows): return self._upsert_statement(IncomeStatement, rows)
    def upsert_balance_sheets(self, rows): return self._upsert_statement(BalanceSheet, rows)
    def upsert_cash_flows(self, rows): return self._upsert_statement(CashFlow, rows)

    def upsert_financial_indicators(self, rows: Iterable[dict[str, Any]]) -> UpsertResult:
        columns = ("roe_pct", "roe_waa_pct", "roe_diluted_pct", "roa_pct", "gross_margin_pct", "net_margin_pct", "debt_to_assets_pct", "current_ratio", "quick_ratio", "eps_cny", "bps_cny", "operating_cash_flow_per_share_cny", "revenue_yoy_pct", "net_profit_yoy_pct", "deducted_net_profit_yoy_pct") + _PROVENANCE
        return upsert_rows(self.session, FinancialIndicator, rows, [FinancialIndicator.ts_code, FinancialIndicator.end_date, FinancialIndicator.ann_date], columns, self.chunk_size)
