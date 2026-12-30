"""Read-side repository for financial statements and indicators."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.financial import BalanceSheet, CashFlow, FinancialIndicator, IncomeStatement

_MODELS = {"income_statement": IncomeStatement, "balance_sheet": BalanceSheet, "cash_flow": CashFlow, "financial_indicator": FinancialIndicator}


class SqlFinancialRepository:
    def __init__(self, session: Session):
        self.session = session

    def _rows(self, dataset: str, ts_code: str, start_date: date, end_date: date, as_of: datetime | None = None):
        model = _MODELS.get(dataset)
        if model is None:
            raise ValueError(f"unknown financial dataset: {dataset}")
        stmt = select(model).where(model.ts_code == ts_code.upper(), model.end_date >= start_date, model.end_date <= end_date)
        if as_of is not None:
            stmt = stmt.where(model.available_at <= as_of)
        order = [model.end_date] + ([model.ann_date] if hasattr(model, "ann_date") else [])
        return list(self.session.scalars(stmt.order_by(*order)))

    def get_income_statements(self, ts_code, start_date, end_date, as_of=None): return self._rows("income_statement", ts_code, start_date, end_date, as_of)
    def get_balance_sheets(self, ts_code, start_date, end_date, as_of=None): return self._rows("balance_sheet", ts_code, start_date, end_date, as_of)
    def get_cash_flows(self, ts_code, start_date, end_date, as_of=None): return self._rows("cash_flow", ts_code, start_date, end_date, as_of)
    def get_financial_indicators(self, ts_code, start_date, end_date, as_of=None): return self._rows("financial_indicator", ts_code, start_date, end_date, as_of)

    def synced_codes(self, dataset: str, start_date: date, target_end_date: date | None = None) -> set[str]:
        model = _MODELS.get(dataset)
        if model is None:
            raise ValueError(f"unknown financial dataset: {dataset}")
        stmt = select(model.ts_code).where(model.end_date >= start_date)
        if target_end_date is not None:
            stmt = stmt.group_by(model.ts_code).having(func.max(model.end_date) >= target_end_date)
        else:
            stmt = stmt.distinct()
        return set(self.session.scalars(stmt))

    def count_rows(self, dataset: str) -> int:
        model = _MODELS.get(dataset)
        if model is None:
            raise ValueError(f"unknown financial dataset: {dataset}")
        return int(self.session.execute(select(func.count()).select_from(model)).scalar_one())
