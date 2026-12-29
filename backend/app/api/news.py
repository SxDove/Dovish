"""HTTP adapter for stock news. Business logic lives in ``services.news``."""
from fastapi import APIRouter, Query

from app.services.news import news_service

router = APIRouter(tags=["news"])


@router.get("/api/news/search")
def search_stock_news(
    stock_code: str = Query(..., description="股票代码，如 300750"),
    stock_name: str = Query("", description="股票名称"),
    limit: int = Query(10, description="返回条数"),
):
    """搜索个股新闻；数据权限或上游故障时返回空结果和 warning。"""
    return news_service.search_stock_news(
        stock_code=stock_code,
        stock_name=stock_name,
        limit=limit,
    )
