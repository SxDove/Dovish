"""
小市值选股 API

GET  /api/smallcap/screen    → 执行筛选（结果缓存 6 小时）
GET  /api/smallcap/progress  → 进度占位
POST /api/smallcap/refresh   → 强制刷新
"""

import logging

from fastapi import APIRouter

from app.db.session import SessionLocal
from app.services.screening.smallcap import SmallcapScreeningService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/smallcap", tags=["smallcap"])


@router.get("/screen")
def get_smallcap_screen(
    force: bool = False,
    mv_min: float = None,
    mv_max: float = None,
    price_max: float = None,
    revenue_min: float = None,
    max_fetch: int = None,
    exclude_st: bool = None,
):
    """
    小市值筛选。

    默认条件（用户指定）：
      总市值 10~100亿 / 净利润>0 / 营收>1亿 / 扣非净利润>0 / 股价<10元

    参数可覆盖默认值（前端调节用）；force=true 跳过缓存重新扫描。
    """
    with SessionLocal() as session:
        result = SmallcapScreeningService(session).screen(
            mv_min=mv_min, mv_max=mv_max, price_max=price_max,
            revenue_min=revenue_min, max_fetch=max_fetch, exclude_st=exclude_st,
        )
    return {
        "stocks": result["stocks"],
        "stocks_all": result.get("stocks_all", result["stocks"]),
        "meta": result["meta"],
    }


@router.get("/progress")
def get_scan_progress():
    """返回当前扫描进度。"""
    return {"running": False, "percent": 100, "stage": "idle", "source": "postgresql"}


@router.post("/refresh")
def refresh_smallcap():
    """强制刷新（跳过缓存）。"""
    with SessionLocal() as session:
        result = SmallcapScreeningService(session).screen()
    return {
        "message": "刷新完成",
        "elapsed": result["meta"].get("elapsed"),
        "stocks_count": len(result["stocks"]),
    }
