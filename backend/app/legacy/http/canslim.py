"""
CANSLIM 选股 API

GET  /api/canslim/screen    → 全市场扫描，返回 ≥5 分全部结果
GET  /api/canslim/progress  → 扫描进度（用于前端进度条轮询）
POST /api/canslim/refresh   → 强制刷新缓存
"""

import logging
import time
from fastapi import APIRouter

from app.core.paths import CACHE_DIR
from app.legacy.services.canslim import canslim_screen, get_progress, list_cache_dates, get_computation_status

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/canslim", tags=["canslim"])


@router.get("/screen")
def get_canslim_screen(force: bool = False, date: str = None):
    """
    运行 CANSLIM 全市场扫描。
    - date 为空：获取/扫描今天数据
    - date=YYYYMMDD：读取指定日期缓存（不扫描）
    - force=true：强制重新扫描今天
    """
    result = canslim_screen(force_refresh=force, date=date)
    return {
        "stocks": result["stocks"],
        "stocks_all": result.get("stocks_all", result["stocks"]),
        "meta": result["meta"],
    }


@router.get("/progress")
def get_scan_progress():
    """返回当前扫描进度。"""
    return get_progress()


@router.get("/status")
def get_scan_status():
    """返回后台计算状态（是否忙、进度、是否完成）。"""
    return get_computation_status()


@router.get("/sectors")
def get_sector_rankings():
    """返回 5/10/20 日板块涨幅排名"""
    from app.legacy.services.canslim import _market_today_str, _calc_sector_rankings
    today = _market_today_str()
    data = _calc_sector_rankings(today)
    return data


@router.get("/dates")
def get_cache_dates():
    """列出有缓存的日期列表。"""
    import logging
    dates = list_cache_dates()
    logging.getLogger(__name__).info(f"dates endpoint called, returning {len(dates)} dates")
    return {"dates": dates}


@router.get("/lookup")
def lookup_stock(code: str):
    """查询单只股票的 CANSLIM 评分（从缓存中查找，缓存无则实时计算）"""
    import json
    from datetime import datetime, timedelta

    cache_dir = CACHE_DIR
    for i in range(3):
        d = (datetime.now() - timedelta(days=i)).strftime("%Y%m%d")
        f = cache_dir / f"canslim_{d}.json"
        if f.exists():
            with open(f, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            all_stocks = data.get("stocks_all", data.get("stocks", []))
            for s in all_stocks:
                if s["code"] == code:
                    # 检查缓存中财务数据是否缺失（限速导致"暂无"）
                    c_val = s.get("details", {}).get("C", {}).get("value", "")
                    a_roe = s.get("details", {}).get("A", {}).get("roe", "")
                    need_refresh = (c_val == "暂无" or a_roe == "暂无")
                    if need_refresh:
                        logger.info(f"缓存中 {code} 财务数据缺失，重新获取财务数据")
                        try:
                            from app.legacy.services.canslim import _fetch_financial_single, _fetch_chart_single, _calc_score
                            # 只重取财务数据
                            fin = _fetch_financial_single(code)[1]
                            if fin.get("np_cut_yoy") is not None or fin.get("roe") is not None:
                                chart = _fetch_chart_single(code)[1]
                                # 财务数据补全成功，重新打分
                                stock = dict(s)
                                details = dict(stock.get("details", {}))
                                circ_mv = float(stock["details"].get("流通市值", "0").replace("亿", "")) * 1e8 if "亿" in stock["details"].get("流通市值", "") else 0
                                turnover = float(stock["details"].get("换手率", "0%").replace("%", "")) / 100.0 if "%" in stock["details"].get("换手率", "") else 0
                                rps = stock["details"].get("RPS", 0)
                                market_ok = data.get("meta", {}).get("market_ok", False)
                                if isinstance(market_ok, str):
                                    market_ok = market_ok == "True"
                                industry = stock.get("industry", "")
                                score_val, new_details = _calc_score(
                                    code, stock["name"], circ_mv, turnover, rps, market_ok, fin,
                                    chart,
                                    industry=industry, top_sectors=set()
                                )
                                # 保留原始缓存中的非财务维度（G 板块/M 大势/N 形态/S 市值/L 强度/I 换手）
                                for dim_k in ["G"]:
                                    if dim_k in details and not new_details.get(dim_k, {}).get("pass"):
                                        new_details[dim_k] = details[dim_k]
                                # 保留流通市值/换手率/RPS 等辅助字段
                                new_details["流通市值"] = details.get("流通市值", "")
                                new_details["换手率"] = details.get("换手率", "")
                                new_details["RPS"] = details.get("RPS", 0)
                                stock["details"] = new_details
                                stock["score"] = score_val
                                logger.info(f"缓存 {code} 财务数据刷新成功: C={fin.get('np_cut_yoy')}, ROE={fin.get('roe')}, CAGR={fin.get('avg_growth_5yr')}")
                                return {"found": True, "stock": stock, "meta": data.get("meta", {}), "cache_date": d}
                        except Exception as e:
                            logger.warning(f"缓存 {code} 财务数据刷新失败: {e}")
                    # 缓存有数据但可能缺动量，补一下
                    try:
                        from app.legacy.services.canslim import _fetch_chart_single
                        _chart = _fetch_chart_single(code)[1]
                        _mom = _chart.get("momentum_score", 0)
                        if _mom != 0:
                            _details = dict(s.get("details", {}))
                            _details["I"] = {
                                "pass": bool(_mom >= 0.2), "value": f"{_mom:.4f}",
                                "desc": "25日动量（年化×R²，五福算法）", "threshold": "≥0.2",
                                "momentum_annualized": _chart.get("momentum_annualized", 0),
                                "momentum_r2": _chart.get("momentum_r2", 0), "momentum_score": _mom,
                            }
                            s = dict(s)
                            s["details"] = _details
                    except: pass
                    return {"found": True, "stock": s, "meta": data.get("meta", {}), "cache_date": d}
            break
    # 实时计算单只
    t0 = time.time()
    try:
        from app.legacy.services.canslim import (_batch_calc_rps_fast, _fetch_financial_single,
                                          _fetch_chart_single, _check_market_trend, _calc_score,
                                          MIN_MARKET_CAP, MAX_MARKET_CAP)
        from app.data_sources.tushare.client import get_client
        import numpy as np

        ts = get_client()

        # ── RPS：全市场快照 → 百分位排名 ──
        rps_map = _batch_calc_rps_fast([code])  # 返回全市场所有股票的原始涨幅
        rps_percentile = 0
        if rps_map:
            values = np.array(list(rps_map.values()))
            if len(values) > 1:
                all_codes = list(rps_map.keys())
                ranks = np.argsort(np.argsort(values))
                for idx, c in enumerate(all_codes):
                    pct = ranks[idx] / max(len(values) - 1, 1) * 100
                    rps_map[c] = round(pct, 1)
            rps_percentile = rps_map.get(code, 0)

        # ── 行情数据（含凌晨回退） ──
        trade_date = ts.latest_trade_date()
        df_basic = ts.daily_basic(trade_date=trade_date)
        if df_basic is None or df_basic.empty:
            from app.legacy.services.canslim import _get_prev_trade_date
            prev = _get_prev_trade_date(trade_date)
            if prev:
                trade_date = prev
                df_basic = ts.daily_basic(trade_date=trade_date)
        df_daily = ts.daily(trade_date=trade_date)
        if (df_daily is None or df_daily.empty) and prev:
            df_daily = ts.daily(trade_date=prev)

        tc = code[:6] + (".SH" if code.startswith(("6", "9")) else ".SZ")

        # ── 市值 + 换手率 + 价格 ──
        circ_mv = 0; turnover = 0; price = 0; change = 0
        if df_basic is not None and not df_basic.empty:
            mt = df_basic[df_basic["ts_code"] == tc]
            if not mt.empty:
                circ_mv = float(mt.iloc[0].get("circ_mv", 0)) * 1e4
                turnover = float(mt.iloc[0].get("turnover_rate", 0)) / 100.0
                price = float(mt.iloc[0].get("close", 0))
                change = float(mt.iloc[0].get("pct_chg", 0))
        if df_daily is not None and not df_daily.empty and price == 0:
            mt = df_daily[df_daily["ts_code"] == tc]
            if not mt.empty:
                price = float(mt.iloc[0].get("close", 0))
                change = float(mt.iloc[0].get("pct_chg", 0))

        # ── 股票名称 + 行业 ──
        name = code
        industry = ""
        try:
            df_stock = ts.stock_basic()
            if df_stock is not None:
                m = df_stock[df_stock["ts_code"] == tc]
                if not m.empty:
                    name = m.iloc[0]["name"]
                    industry = str(m.iloc[0].get("industry", ""))
        except Exception:
            pass

        # ── 财务 + K线 + 大势 ──
        fin = _fetch_financial_single(code)[1]
        chart = _fetch_chart_single(code)[1]
        market_ok = _check_market_trend()

        score, details = _calc_score(code, name, circ_mv, turnover, rps_percentile, market_ok, fin, chart)
        details['流通市值'] = f"{circ_mv/1e8:.1f}亿" if circ_mv else "-"
        details['换手率'] = f"{turnover*100:.2f}%" if turnover else "-"
        details['RPS'] = rps_percentile

        elapsed = round(time.time() - t0, 1)

        stock = {
            "code": code,
            "name": name,
            "score": score,
            "industry": industry,
            "price": price,
            "change_pct": change,
            "details": details,
        }
        meta = {
            "total_screened": 1,
            "total_all": len(rps_map) if rps_map else 0,
            "total_rps_base": len(rps_map) if rps_map else 0,
            "elapsed": elapsed,
            "cached_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "top_n": 1,
            "rps_window": "IBD三窗口(250d*63%+125d*21%+50d*16%)",
            "market_cap_range": f"{MIN_MARKET_CAP/1e8:.0f}亿 ~ {MAX_MARKET_CAP/1e8:.0f}亿（流通市值）",
            "market_ok": bool(market_ok),
            "market_tip": "市场处于均线上方，适合操作" if market_ok else "沪深300在200日均线下方，市场偏弱，谨慎操作",
            "data_source": "tushare",
            "data_completeness": {
                "rps": f"{len(rps_map)}只全市场排名" if rps_map else "无",
                "financial": "实时计算",
                "chart": "实时计算",
            },
        }
        return {"found": True, "stock": stock, "meta": meta}

    except Exception as e:
        logger.exception(f"个股查询失败 {code}")
        return {"found": False, "code": code, "msg": f"计算失败: {str(e)[:200]}"}


@router.post("/refresh")
def refresh_canslim():
    """强制刷新 CANSLIM 计算缓存。"""
    result = canslim_screen(force_refresh=True)
    return {"message": "刷新完成", "elapsed": result["meta"]["elapsed"], "stocks_count": len(result["stocks"])}
