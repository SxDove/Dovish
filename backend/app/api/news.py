"""HTTP adapters for retained stock and global news features."""
from fastapi import APIRouter, Query

from app.services.news import news_service

router = APIRouter(tags=["news"])


@router.get("/api/global-news")
def global_news(
    limit: int = Query(50, description="返回条数", ge=1, le=200),
    category: str = Query("", description="分类过滤，如 股票、基金、期货、全球"),
):
    """获取东方财富 7×24 全球财经快讯。"""
    return news_service.get_global_news(limit=limit, category=category)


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
