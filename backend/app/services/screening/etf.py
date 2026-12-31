"""ETF sector overview assembled from cloud PostgreSQL facts and pure analytics."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.repositories.market_reader import SqlMarketRepository
from app.services.analytics.etf import calculate_etf_card
from app.services.etf_catalog import ETF_POOL, ETF_POOL_CODES

_CN = timezone(timedelta(hours=8))
_FETCH_WINDOW_DAYS = 180


def _f(value: Decimal | None) -> float:
    return 0.0 if value is None else float(value)


class EtfScreeningService:
    def __init__(self, session: Session):
        self.market = SqlMarketRepository(session)

    def overview(self, trade_date: date | None = None) -> dict:
        chosen = trade_date or self.market.get_latest_trade_date("etf_daily")
        if chosen is None:
            return {"date": "", "total": 0, "pool": len(ETF_POOL), "stocks": [], "source": "postgresql"}

        as_of = datetime.combine(chosen, time(16), tzinfo=_CN).astimezone(timezone.utc)
        start = chosen - timedelta(days=_FETCH_WINDOW_DAYS)
        rows = self.market.get_etf_ohlc_series_for_codes(list(ETF_POOL_CODES), start, chosen, as_of)
        grouped: dict[str, list] = defaultdict(list)
        for row in rows:
            grouped[row.ts_code].append(row)

        cards = []
        for item in ETF_POOL:
            series = grouped.get(item.ts_code, [])
            if not series:
                continue
            card = calculate_etf_card(
                item.ts_code,
                item.name,
                item.attr,
                item.industry,
                [row.trade_date.strftime("%Y%m%d") for row in series],
                [_f(row.open_price_cny) for row in series],
                [_f(row.high_price_cny) for row in series],
                [_f(row.low_price_cny) for row in series],
                [_f(row.close_price_cny) for row in series],
            )
            if card is not None:
                cards.append(card)

        return {
            "date": chosen.strftime("%Y%m%d"),
            "total": len(cards),
            "pool": len(ETF_POOL),
            "stocks": cards,
            "source": "postgresql",
        }
