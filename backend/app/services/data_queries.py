"""Read-only application services backed exclusively by PostgreSQL repositories."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.repositories.financial_reader import SqlFinancialRepository
from app.repositories.market_reader import SqlMarketRepository
from app.repositories.metadata_reader import SqlMetadataRepository


def _json_value(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _row_dict(row, *, include_raw: bool = False) -> dict:
    result = {}
    for column in inspect(row.__class__).columns:
        if column.key == "raw_payload" and not include_raw:
            continue
        result[column.key] = _json_value(getattr(row, column.key))
    return result


class DataQueryService:
    """Typed query facade used by HTTP adapters and future Agent tools."""

    def __init__(self, session: Session):
        self.metadata = SqlMetadataRepository(session)
        self.market = SqlMarketRepository(session)
        self.financial = SqlFinancialRepository(session)

    @staticmethod
    def _as_of(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

    def get_instrument(self, ts_code: str) -> dict | None:
        row = self.metadata.get_instrument(ts_code)
        return _row_dict(row) if row else None

    def list_instruments(self, asset_type=None, exchange=None, list_status=None, limit=None) -> list[dict]:
        rows = self.metadata.list_instruments(asset_type, exchange, list_status, limit)
        return [_row_dict(row) for row in rows]

    def get_prices(self, ts_code: str, start_date: date, end_date: date, adjust: str = "none", as_of: datetime | None = None) -> list[dict]:
        if adjust not in {"none", "qfq", "hfq"}:
            raise ValueError("adjust must be one of: none, qfq, hfq")
        prices = self.market.get_daily_prices(ts_code, start_date, end_date, self._as_of(as_of))
        factors = {item.trade_date: item.adjustment_factor for item in self.market.get_adj_factors(ts_code, start_date, end_date, self._as_of(as_of))}
        base_factor = factors.get(prices[-1].trade_date) if prices else None
        result = []
        for item in prices:
            factor = factors.get(item.trade_date)
            if adjust == "none":
                multiplier = Decimal("1")
            elif adjust == "hfq":
                multiplier = factor
            else:
                multiplier = factor / base_factor if factor is not None and base_factor else None
            row = _row_dict(item)
            row["adjustment_factor"] = _json_value(factor)
            row["adjust_mode"] = adjust
            for key in ("open_price_cny", "high_price_cny", "low_price_cny", "close_price_cny", "prev_close_price_cny", "price_change_cny"):
                original = getattr(item, key)
                if adjust == "none":
                    row[key] = _json_value(original)
                else:
                    row[key] = float(original * multiplier) if original is not None and multiplier is not None else None
            result.append(row)
        return result

    def get_daily_basics(self, ts_code: str, start_date: date, end_date: date, as_of: datetime | None = None) -> list[dict]:
        return [_row_dict(row) for row in self.market.get_daily_basics(ts_code, start_date, end_date, self._as_of(as_of))]

    def get_financial(self, dataset: str, ts_code: str, start_date: date, end_date: date, as_of: datetime | None = None) -> list[dict]:
        method = {"income": self.financial.get_income_statements, "balance": self.financial.get_balance_sheets, "cash": self.financial.get_cash_flows, "indicator": self.financial.get_financial_indicators}.get(dataset)
        if method is None:
            raise ValueError("statement must be one of: income, balance, cash, indicator")
        return [_row_dict(row) for row in method(ts_code, start_date, end_date, self._as_of(as_of))]
