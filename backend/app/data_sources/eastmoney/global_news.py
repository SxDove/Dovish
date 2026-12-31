"""Eastmoney 7x24 global financial news adapter.

This module only calls and normalizes the provider. Caching and response
shaping belong to the application service layer.
"""
from __future__ import annotations

import random
import threading
import time
from typing import Any

import requests

_URL = "https://np-weblist.eastmoney.com/comm/web/getFastNewsList"
_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
_CATEGORY_COLUMNS = {"股票": "102", "基金": "103", "期货": "104", "全球": "102"}


class EastmoneyGlobalNewsSource:
    def __init__(self, session: requests.Session | None = None, min_interval: float = 1.0):
        self._session = session or requests.Session()
        self._session.headers.update({"User-Agent": _USER_AGENT, "Referer": "https://finance.eastmoney.com/"})
        self._min_interval = max(0.0, min_interval)
        self._last_call = 0.0
        self._lock = threading.Lock()

    def _throttled_get(self, params: dict[str, Any], headers: dict[str, str]) -> requests.Response:
        with self._lock:
            wait = self._min_interval - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait + random.uniform(0.1, 0.5))
            try:
                return self._session.get(_URL, params=params, headers=headers, timeout=15)
            finally:
                self._last_call = time.time()

    def fetch_global_news(self, limit: int = 50, category: str = "") -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "client": "web",
            "biz": "web_724",
            "fastColumn": _CATEGORY_COLUMNS.get(category, "102"),
            "sortEnd": "",
            "pageSize": limit,
            "req_trace": str(int(time.time() * 1000)),
        }
        headers = {"User-Agent": _USER_AGENT, "Referer": "https://finance.eastmoney.com/a/czqyw.html"}
        response = self._throttled_get(params, headers)
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) else None
        raw_items = data.get("fastNewsList") if isinstance(data, dict) else None
        if not raw_items:
            return []
        return [self._normalize(item, category or "全球") for item in raw_items]

    @staticmethod
    def _normalize(item: dict[str, Any], fallback_category: str = "全球") -> dict[str, Any]:
        summary = item.get("digest", "") or item.get("summary", "")
        title = item.get("title", "") or summary
        content = summary
        if content.startswith("【") and "】" in content:
            prefix, remainder = content[1:].split("】", 1)
            if prefix.strip() == title.strip():
                content = remainder.strip()
        if content == title:
            content = ""
        url = item.get("url_w") or item.get("url_m") or ""
        article_code = item.get("art_code") or item.get("code")
        if not url and article_code:
            url = f"https://finance.eastmoney.com/a/{article_code}.html"
        return {
            "title": title,
            "time": item.get("showTime") or item.get("showtime", ""),
            "source": "东财7×24",
            "url": url,
            "content": content,
            "category": item.get("column_name") or item.get("columnName") or fallback_category,
        }
