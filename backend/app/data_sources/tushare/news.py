"""Tushare news adapter. It returns provider data without caching or HTTP logic."""
from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from app.data_sources.tushare.client import TushareClient, get_client


class TushareNewsSource:
    """Encapsulate the Tushare ``major_news`` endpoint."""

    def __init__(self, client_factory: Callable[[], TushareClient] = get_client):
        self._client_factory = client_factory

    def fetch_major_news(self, start_date: str, end_date: str, limit: int) -> pd.DataFrame:
        client = self._client_factory()
        client.wait_for_rate_limit()
        frame = client.pro.major_news(
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
        return frame if frame is not None else pd.DataFrame()
