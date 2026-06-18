"""信号分析 API"""

import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Query
from app.tushare_client import get_client, _normalize_tscode

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/signals", tags=["signals"])


@router.get("/market")
def get_market_overview():
    """大盘总览: 多指数综合判断"""
    from app.services.signals import compute_market_overview
    return compute_market_overview()


@router.get("/panel")
def get_signal_panel(code: str = Query(..., description="股票代码，如 600519"),
                     date: str = Query("", description="分析截止日期 YYYYMMDD")):
    """获取单只股票的完整信号面板，支持指定日期"""
    ts = get_client()
    ts_code = _normalize_tscode(code)

    end_date = date if date else datetime.now().strftime("%Y%m%d")
    start = datetime.strptime(end_date, "%Y%m%d") - timedelta(days=400)

    df = ts.daily(ts_code=ts_code,
                   start_date=start.strftime("%Y%m%d"),
                   end_date=end_date)
    if df is None or len(df) < 60:
        return {"code": code, "error": "数据不足（最少需要 60 个交易日）", "signals": {}}

    # 查股票名称
    name = code
    try:
        df_stock = ts.stock_basic()
        if df_stock is not None:
            match = df_stock[df_stock["ts_code"] == ts_code]
            if not match.empty:
                name = match.iloc[0]["name"]
    except Exception:
        pass

    from app.services.signals import compute_signal_panel
    result = compute_signal_panel(code, df)
    result["name"] = name
    return result
