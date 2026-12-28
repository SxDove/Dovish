# -*- coding: utf-8 -*-
"""个股新闻查询 — 仅使用 Tushare，不再降级到其他数据源。"""

import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Query

logger = logging.getLogger(__name__)
router = APIRouter(tags=["news"])


@router.get("/api/news/search")
def search_stock_news(
    stock_code: str = Query(..., description="股票代码，如 300750"),
    stock_name: str = Query("", description="股票名称"),
    limit: int = Query(10, description="返回条数"),
):
    """搜索个股新闻。只调用 Tushare；权限或数据不可用时返回空结果和 warning。"""
    from app.cache import get_cache, set_cache
    from app.tushare_client import get_client

    cache_key = f"stock_news_{stock_code}"
    cached = get_cache(cache_key, ttl=600)
    if cached is not None:
        return cached

    response = {
        "stock_code": stock_code,
        "stock_name": stock_name,
        "total": 0,
        "results": [],
        "source": "tushare",
    }

    end = datetime.now()
    start = end - timedelta(days=3)
    try:
        ts = get_client()
        ts.wait_for_rate_limit()
        df = ts.pro.major_news(
            start_date=start.strftime("%Y%m%d"),
            end_date=end.strftime("%Y%m%d"),
            limit=max(limit * 5, 50),
        )
    except Exception as exc:
        logger.warning("Tushare major_news 不可用: %s", exc)
        response["warning"] = f"Tushare major_news 暂不可用或当前 Token 无权限: {exc}"
        return response

    if df is None or df.empty:
        return response

    results = []
    for _, row in df.iterrows():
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
