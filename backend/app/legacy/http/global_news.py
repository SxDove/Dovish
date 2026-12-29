"""
全球资讯 API — 东财 7×24 快讯

GET /api/global-news  → 获取全球财经快讯
"""

import logging
import time
import random
import requests
from fastapi import APIRouter, Query

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/global-news", tags=["global-news"])

# ── 东财防封配置 ─────────────────────────────────────────────
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
EM_SESSION = requests.Session()
EM_SESSION.headers.update({
    "User-Agent": UA,
    "Referer": "https://finance.eastmoney.com/",
})

EM_MIN_INTERVAL = 1.0
_em_last_call = [0.0]


def em_get(url: str, params: dict = None, headers: dict = None, timeout: int = 15):
    """东财统一请求入口：自动节流 + 复用 session"""
    wait = EM_MIN_INTERVAL - (time.time() - _em_last_call[0])
    if wait > 0:
        time.sleep(wait + random.uniform(0.1, 0.5))
    try:
        return EM_SESSION.get(url, params=params, headers=headers, timeout=timeout)
    finally:
        _em_last_call[0] = time.time()


@router.get("")
def get_global_news(
    limit: int = Query(50, description="返回条数", ge=1, le=200),
    category: str = Query("", description="分类过滤，如 股票、基金、期货 等")
):
    """
    获取东财 7×24 全球财经快讯
    
    返回：
    - news: 快讯列表，每条包含 title、time、source、url、content
    """
    try:
        # 使用东财7x24直播API
        url = "https://np-weblist.eastmoney.com/comm/web/getFastNewsList"
        params = {
            "client": "web",
            "biz": "web_724",
            "fastColumn": "102",  # 102=全球资讯
            "sortEnd": "",
            "pageSize": limit,
            "req_trace": str(int(time.time() * 1000)),
        }
        
        # 根据分类过滤
        category_map = {
            "股票": "102",
            "基金": "103",
            "期货": "104",
            "全球": "102",
        }
        if category:
            params["fastColumn"] = category_map.get(category, "102")
        
        headers = {
            "User-Agent": UA,
            "Referer": "https://finance.eastmoney.com/a/czqyw.html",
        }
        
        r = em_get(url, params=params, headers=headers, timeout=15)
        data = r.json()
        
        if not data.get("data") or not data["data"].get("fastNewsList"):
            logger.warning(f"全球资讯返回空: {data}")
            return {"news": [], "total": 0}
        
        news_list = []
        for item in data["data"]["fastNewsList"]:
            # 提取新闻内容
            title = item.get("title", "") or item.get("digest", "")
            content = item.get("digest", "")
            if content == title:
                content = ""
            
            # 提取时间
            show_time = item.get("showtime", "")
            
            # 提取URL
            news_url = ""
            if item.get("url_w"):
                news_url = item["url_w"]
            elif item.get("url_m"):
                news_url = item["url_m"]
            elif item.get("art_code"):
                news_url = f"https://finance.eastmoney.com/a/{item['art_code']}.html"
            
            news_list.append({
                "title": title,
                "time": show_time,
                "source": "东财7×24",
                "url": news_url,
                "content": content,
                "category": item.get("column_name", "全球"),
            })
        
        return {
            "news": news_list,
            "total": len(news_list),
        }
        
    except Exception as e:
        logger.exception(f"全球资讯获取失败")
        return {"error": str(e), "news": [], "total": 0}
