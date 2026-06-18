"""
通用数据代理 — 支持 akshare + tushare 双数据源

akshare: /api/akshare/*
tushare: /api/tushare/*
"""

import time
from typing import Any, Dict, List

import akshare as ak
import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(tags=["data-proxy"])

# ════════════════════════════════════════════
#  akshare 代理
# ════════════════════════════════════════════

AKSHARE_PREFIXES = ("stock_", "fund_", "index_", "bond_", "macro_", "news_")
FUNCTION_WHITELIST = {name for name in dir(ak) if name.startswith(AKSHARE_PREFIXES)}


class AkshareRequest(BaseModel):
    function: str
    params: Dict[str, Any] = {}


def _serialize(obj: Any):
    """Convert pandas/numpy types to JSON-safe Python types."""
    if isinstance(obj, pd.DataFrame):
        return obj.replace([np.nan, pd.NaT, np.inf, -np.inf], None).to_dict(orient="records")
    elif isinstance(obj, pd.Series):
        return obj.replace([np.nan, pd.NaT, np.inf, -np.inf], None).to_dict()
    elif isinstance(obj, np.ndarray):
        return obj.tolist()
    elif isinstance(obj, (np.integer,)):
        return int(obj)
    elif isinstance(obj, (np.floating,)):
        return float(obj)
    return obj


@router.get("/api/akshare/functions")
def list_akshare_functions() -> Dict[str, List[str]]:
    """列出所有可用的 akshare 函数"""
    groups: Dict[str, List[str]] = {}
    for name in sorted(FUNCTION_WHITELIST):
        prefix = "_".join(name.split("_")[:2])
        groups.setdefault(prefix, []).append(name)
    return groups


@router.post("/api/akshare/call")
def call_akshare(req: AkshareRequest):
    """调用任意白名单内的 akshare 函数"""
    if req.function not in FUNCTION_WHITELIST:
        safe_names = [f for f in sorted(FUNCTION_WHITELIST) if req.function in f][:5]
        raise HTTPException(
            status_code=400,
            detail={
                "error": f"Function '{req.function}' not allowed. Did you mean: {safe_names}",
            },
        )

    fn = getattr(ak, req.function, None)
    if fn is None:
        raise HTTPException(status_code=404, detail={"error": f"Function '{req.function}' not found"})

    try:
        start = time.time()
        result = fn(**req.params)
        elapsed = round(time.time() - start, 2)
        serialized = _serialize(result)
        return {"function": req.function, "elapsed": elapsed, "data": serialized}
    except Exception as e:
        raise HTTPException(status_code=500, detail={"error": f"Error calling {req.function}: {str(e)}"})


# ════════════════════════════════════════════
#  tushare 代理
# ════════════════════════════════════════════

# tushare pro_api 提供的白名单接口
TUSHARE_WHITELIST = {
    # 股票
    "stock_basic", "trade_cal", "new_share", "stock_company",
    "daily", "weekly", "monthly", "adj_factor", "daily_basic",
    "stk_mins", "stk_limit", "suspend_d",
    # 财务
    "income", "balancesheet", "cashflow", "fina_indicator",
    "fina_mainbz", "forecast", "express",
    # 参考
    "dividend", "share_float", "stk_holdernumber",
    "top10_holders", "top10_floatholders",
    "pledge_stat", "repurchase", "block_trade",
    # 特色
    "top_list", "top_inst", "limit_list_d",
    "moneyflow", "moneyflow_hsgt", "hk_hold",
    "margin", "margin_detail",
    # 板块
    "ths_index", "ths_member",
    # 指数
    "index_basic", "index_daily", "index_weight",
    "index_weekly", "index_monthly",
    # 基金
    "fund_basic", "fund_nav", "fund_daily", "fund_portfolio",
    # 期货
    "fut_basic", "fut_daily", "fut_holding", "fut_settle",
    # 港股
    "hk_basic", "hk_daily", "hk_mins",
    # 美股
    "us_basic", "us_daily",
    # 宏观
    "cn_gdp", "cn_cpi", "cn_ppi", "cn_m", "cn_pmi",
    "shibor", "cn_lpr",
    # 新闻
    "news", "major_news",
    # 可转债
    "cb_basic", "cb_daily",
}

# 只读参数白名单，防止注入
TUSHARE_SAFE_PARAMS = {
    "ts_code", "symbol", "trade_date", "start_date", "end_date",
    "period", "exchange", "list_status", "fields",
    "limit", "offset", "src", "is_hs", "adj", "asset",
    "market", "index_code", "level", "area", "industry",
}


class TushareCallRequest(BaseModel):
    api_name: str
    params: Dict[str, Any] = {}


@router.get("/api/tushare/apis")
def list_tushare_apis() -> Dict[str, List[str]]:
    """列出所有可用的 tushare API 接口"""
    categories = {
        "股票行情": ["daily", "weekly", "monthly", "adj_factor", "daily_basic", "stk_mins", "stk_limit"],
        "股票基础": ["stock_basic", "trade_cal", "new_share", "stock_company", "namechange"],
        "财务数据": ["income", "balancesheet", "cashflow", "fina_indicator", "fina_mainbz", "forecast", "express"],
        "参考数据": ["dividend", "share_float", "stk_holdernumber", "top10_holders", "pledge_stat", "repurchase"],
        "特色数据": ["top_list", "limit_list_d", "moneyflow", "margin"],
        "板块概念": ["ths_index", "ths_member"],
        "指数": ["index_basic", "index_daily", "index_weight"],
        "基金": ["fund_basic", "fund_nav", "fund_daily", "fund_portfolio"],
        "期货": ["fut_basic", "fut_daily", "fut_holding"],
        "港股": ["hk_basic", "hk_daily", "hk_mins"],
        "美股": ["us_basic", "us_daily"],
        "宏观经济": ["cn_gdp", "cn_cpi", "cn_ppi", "cn_m", "cn_pmi", "shibor", "cn_lpr"],
        "新闻舆情": ["news", "major_news"],
        "可转债": ["cb_basic", "cb_daily"],
    }
    return categories


@router.post("/api/tushare/call")
def call_tushare(req: TushareCallRequest):
    """调用 tushare API 并返回 JSON 结果。"""
    if req.api_name not in TUSHARE_WHITELIST:
        similar = [n for n in sorted(TUSHARE_WHITELIST) if req.api_name in n][:5]
        raise HTTPException(
            status_code=400,
            detail={
                "error": f"tushare API '{req.api_name}' 不在白名单中。相近的: {similar}",
            },
        )

    # 参数安全检查
    for key in req.params:
        if key not in TUSHARE_SAFE_PARAMS:
            raise HTTPException(
                status_code=400,
                detail={"error": f"参数 '{key}' 不在安全白名单中。安全参数: {sorted(TUSHARE_SAFE_PARAMS)}"},
            )

    try:
        from app.tushare_client import get_client

        ts = get_client()
        start = time.time()

        fn = getattr(ts.pro, req.api_name, None)
        if fn is None:
            raise HTTPException(status_code=404, detail={"error": f"API '{req.api_name}' 不存在"})

        # 自动处理 ts_code 格式
        safe_params = {k: v for k, v in req.params.items() if v is not None}
        df = fn(**safe_params)
        elapsed = round(time.time() - start, 2)

        if df is None or df.empty:
            return {"api": req.api_name, "elapsed": elapsed, "data": [], "count": 0}

        serialized = _serialize(df)
        return {
            "api": req.api_name,
            "elapsed": elapsed,
            "count": len(serialized),
            "data": serialized,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail={"error": f"调用 {req.api_name} 失败: {str(e)}"})
