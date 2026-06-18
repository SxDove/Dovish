# -*- coding: utf-8 -*-
"""个股新闻查询 — tushare 主 + akshare 备"""

import os
import logging
from fastapi import APIRouter, Query, HTTPException

logger = logging.getLogger(__name__)
router = APIRouter(tags=["news"])


@router.get("/api/news/search")
def search_stock_news(
    stock_code: str = Query(..., description="股票代码，如 300750"),
    stock_name: str = Query("", description="股票名称"),
    limit: int = Query(10, description="返回条数"),
):
    """搜索个股新闻。优先 tushare，降级 akshare（东方财富）。带 10 分钟缓存。"""
    from app.cache import get_cache, set_cache

    cache_key = f"stock_news_{stock_code}"
    cached = get_cache(cache_key, ttl=600)
    if cached is not None:
        return cached

    # ── 1) tushare — 通过 major_news 按代码过滤 ──
    try:
        from app.tushare_client import get_client, _strip_tscode

        ts = get_client()
        # 取最近 3 天重大新闻
        from datetime import datetime, timedelta

        end = datetime.now()
        start = end - timedelta(days=3)
        df = ts.major_news(
            start_date=start.strftime("%Y%m%d"),
            end_date=end.strftime("%Y%m%d"),
            limit=max(limit * 5, 50),
        )
        if df is not None and not df.empty:
            results = []
            for _, row in df.iterrows():
                title = str(row.get("title", ""))
                content = str(row.get("content", ""))
                # 过滤包含股票代码或名称的新闻
                if stock_code in title or stock_code in content:
                    if stock_name and stock_name not in title and stock_name not in content:
                        continue
                    results.append({
                        "title": title,
                        "content": content[:200],
                        "publish_time": str(row.get("datetime", row.get("date", ""))),
                        "source": str(row.get("source", "")),
                        "url": "",
                    })
                if len(results) >= limit:
                    break

            if results:
                resp = {
                    "stock_code": stock_code,
                    "stock_name": stock_name,
                    "total": len(results),
                    "results": results,
                    "source": "tushare",
                }
                set_cache(cache_key, resp)
                return resp
    except Exception as e:
        logger.debug(f"tushare news 失败 {stock_code}: {e}")

    # ── 2) 降级 akshare（东方财富） ──
    try:
        import akshare as ak

        # 绕过代理
        for key in ["HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"]:
            os.environ.pop(key, None)
        df = ak.stock_news_em(symbol=stock_code)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"获取新闻失败: {str(e)}")

    if df.empty:
        return {"stock_code": stock_code, "stock_name": stock_name, "total": 0, "results": []}

    limit = min(limit, 50)
    df = df.head(limit)

    results = []
    for _, row in df.iterrows():
        results.append({
            "title": str(row.get("新闻标题", "")),
            "content": str(row.get("新闻内容", ""))[:200],
            "publish_time": str(row.get("发布时间", "")),
            "source": str(row.get("文章来源", "")),
            "url": str(row.get("新闻链接", "")),
        })

    resp = {
        "stock_code": stock_code,
        "stock_name": stock_name,
        "total": len(results),
        "results": results,
        "source": "akshare",
    }
    set_cache(cache_key, resp)
    return resp
