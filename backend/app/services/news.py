"""Application services for retained stock and global news features."""
from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from app.core.cache import get_cache, set_cache
from app.data_sources.eastmoney.global_news import EastmoneyGlobalNewsSource
from app.data_sources.tushare.news import TushareNewsSource

logger = logging.getLogger(__name__)


class NewsService:
    def __init__(self, source: TushareNewsSource | None = None, global_source: EastmoneyGlobalNewsSource | None = None):
        self.source = source or TushareNewsSource()
        self.global_source = global_source or EastmoneyGlobalNewsSource()

    def get_global_news(self, limit: int = 50, category: str = "") -> dict[str, Any]:
        """Fetch Eastmoney 7x24 flashes while preserving the existing API contract."""
        try:
            items = self.global_source.fetch_global_news(limit=limit, category=category)
            return {"news": items, "total": len(items)}
        except Exception as exc:
            logger.exception("全球资讯获取失败")
            return {"error": str(exc), "news": [], "total": 0}

    def search_stock_news(self, stock_code: str, stock_name: str = "", limit: int = 10) -> dict[str, Any]:
        """Search recent major news for one stock using only Tushare."""
        cache_key = f"stock_news_{stock_code}"
        cached = get_cache(cache_key, ttl=600)
        if cached is not None:
            return cached

        response: dict[str, Any] = {
            "stock_code": stock_code,
            "stock_name": stock_name,
            "total": 0,
            "results": [],
            "source": "tushare",
        }

        end = datetime.now()
        start = end - timedelta(days=3)
        try:
            frame = self.source.fetch_major_news(
                start_date=start.strftime("%Y%m%d"),
                end_date=end.strftime("%Y%m%d"),
                limit=max(limit * 5, 50),
            )
        except Exception as exc:
            logger.warning("Tushare major_news 不可用: %s", exc)
            response["warning"] = f"Tushare major_news 暂不可用或当前 Token 无权限: {exc}"
            return response

        if frame.empty:
            return response

        results = []
        for _, row in frame.iterrows():
            title = str(row.get("title", ""))
            content = str(row.get("content", ""))
            if stock_code in title or stock_code in content:
                if stock_name and stock_name not in title and stock_name not in content:
                    continue
                results.append(
                    {
                        "title": title,
                        "content": content[:200],
                        "publish_time": str(row.get("datetime", row.get("date", ""))),
                        "source": str(row.get("source", "")),
                        "url": "",
                    }
                )
            if len(results) >= limit:
                break

        response["results"] = results
        response["total"] = len(results)
        set_cache(cache_key, response)
        return response


news_service = NewsService()
