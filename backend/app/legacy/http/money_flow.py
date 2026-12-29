"""
资金流向分析 API — 东财数据源

GET /api/money-flow/analysis?code=600519  → 资金流向分析（K线+四档资金流+主力散户成本）
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

import requests
from fastapi import APIRouter, Query

# 导入同花顺 K线客户端
from app.data_sources.legacy.ths_kline import get_ths_client, PERIOD_DAILY

# 导入缓存工具
from app.core.cache import get_cache, set_cache
from app.core.paths import PRIVATE_DIR

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/money-flow", tags=["money-flow"])

# ── 东财防封配置 ─────────────────────────────────────────────
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
EM_SESSION = requests.Session()
EM_SESSION.headers.update({
    "User-Agent": UA,
    "Referer": "https://quote.eastmoney.com/",
})

import time
import random
import os
import json

EM_MIN_INTERVAL = 1.0
_em_last_call = [0.0]

# ── 东财 cookies 加载 ──────────────────────────────────────
COOKIES_FILE = os.fspath(PRIVATE_DIR / "eastmoney_cookies.txt")
EM_COOKIES = {}

def load_cookies():
    """从文件加载东财cookies"""
    global EM_COOKIES
    cookies_path = os.path.abspath(COOKIES_FILE)
    if os.path.exists(cookies_path):
        with open(cookies_path, "r", encoding="utf-8") as f:
            cookies_str = f.read().strip()
        for item in cookies_str.split("; "):
            if "=" in item:
                key, value = item.split("=", 1)
                EM_COOKIES[key] = value
        logger.info(f"已加载东财cookies: {len(EM_COOKIES)} 个")
        # 更新session的cookies
        EM_SESSION.cookies.update(EM_COOKIES)
    else:
        logger.warning(f"东财cookies文件不存在: {cookies_path}")

# 启动时加载cookies
load_cookies()


def em_get(url: str, params: dict = None, headers: dict = None, timeout: int = 15):
    """东财统一请求入口：自动节流 + 复用 session + cookies"""
    wait = EM_MIN_INTERVAL - (time.time() - _em_last_call[0])
    if wait > 0:
        time.sleep(wait + random.uniform(0.1, 0.5))
    try:
        return EM_SESSION.get(url, params=params, headers=headers, timeout=timeout)
    finally:
        _em_last_call[0] = time.time()


# ── 市场前缀规则 ─────────────────────────────────────────────
SH_INDEX = {"000300", "000905", "000016", "000688", "000852", "000010"}


def get_prefix(code: str) -> str:
    """6位代码 → 市场前缀（sh/sz/bj）"""
    c = code.lower().strip()
    if c.endswith((".sh", ".sz", ".bj")):
        return c[-2:]
    if c.startswith(("sh", "sz", "bj")):
        return c[:2]
    if c.startswith("92"):
        return "bj"
    if c.startswith(("5", "6", "9")):
        return "sh"
    if c.startswith(("4", "8")):
        return "bj"
    if c in SH_INDEX:
        return "sh"
    return "sz"


def em_market_code(code: str) -> int:
    """东财 secid 的市场号：沪=1，深/北=0"""
    return 1 if get_prefix(code) == "sh" else 0


def em_secid(code: str) -> str:
    """东财 push2 的 secid，如 `1.600519` / `0.300750`"""
    return f"{em_market_code(code)}.{code}"


# ═══════════════════════════════════════════════════════════════
#  数据获取函数
# ═══════════════════════════════════════════════════════════════

def get_kline_data(code: str, days: int = 120) -> dict:
    """获取K线数据（日线），使用同花顺数据源"""
    try:
        # 使用同花顺 K线客户端
        ths_client = get_ths_client()
        
        # 同花顺需要 tushare 风格的代码（如 600519）
        # 日线返回约 140 条（近 8 个月）
        rows = ths_client.fetch_daily(code, force=False)
        
        if not rows:
            logger.warning(f"同花顺K线无数据: {code}")
            return {}
        
        # 只取最近 days 条
        rows = rows[-days:] if len(rows) > days else rows
        
        dates = []
        opens = []
        closes = []
        highs = []
        lows = []
        volumes = []
        amounts = []
        
        for row in rows:
            # 同花顺返回格式: {dt, open, high, low, close, vol, amount}
            dt = row.get("dt", "")
            if not dt:
                continue
                
            # 转换日期格式：2026-09-04 → 20260904
            date_str = dt.replace("-", "")[:8]
            
            dates.append(date_str)
            opens.append(row.get("open", 0))
            closes.append(row.get("close", 0))
            highs.append(row.get("high", 0))
            lows.append(row.get("low", 0))
            volumes.append(row.get("vol", 0))
            amounts.append(row.get("amount", 0))
        
        return {
            "dates": dates,
            "open": opens,
            "close": closes,
            "high": highs,
            "low": lows,
            "volume": volumes,
            "amount": amounts,
        }
    except Exception as e:
        logger.exception(f"同花顺K线获取失败: {code}")
        return {}


def get_fund_flow_120d(code: str) -> list:
    """获取120日资金流向数据（日级，四档），带缓存"""
    # 缓存 key：money_flow_daily_{code}，TTL: 4小时（日级数据变化不频繁）
    cache_key = f"money_flow_daily_{code}"
    cached = get_cache(cache_key, ttl=14400)  # 4小时
    if cached is not None:
        logger.debug(f"资金流日级缓存命中: {code}")
        return cached
    
    # 缓存未命中，请求东财
    secid = em_secid(code)
    url = "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"
    params = {
        "secid": secid,
        "fields1": "f1,f2,f3,f7",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65",
        "lmt": "120",
    }
    headers = {
        "User-Agent": UA,
        "Referer": "https://quote.eastmoney.com/",
        "Origin": "https://quote.eastmoney.com",
    }
    try:
        r = em_get(url, params=params, headers=headers, timeout=15)
        d = r.json()
    except Exception as e:
        logger.warning(f"资金流请求失败: {e}")
        return []

    klines = (d.get("data") or {}).get("klines") or []
    rows = []
    for line in klines:
        parts = line.split(",")
        if len(parts) >= 7:
            # 东财返回顺序: 日期, 主力净流入, 小单净流入, 中单净流入, 大单净流入, 超大单净流入, ...
            rows.append({
                "date": parts[0],
                "main_net": float(parts[1]) if parts[1] != "-" else 0,      # 主力净流入
                "small_net": float(parts[2]) if parts[2] != "-" else 0,    # 小单净流入
                "mid_net": float(parts[3]) if parts[3] != "-" else 0,      # 中单净流入
                "large_net": float(parts[4]) if parts[4] != "-" else 0,    # 大单净流入
                "super_net": float(parts[5]) if parts[5] != "-" else 0,    # 超大单净流入
            })
    
    # 写入缓存
    if rows:
        set_cache(cache_key, rows)
        logger.debug(f"资金流日级已缓存: {code} ({len(rows)} 条)")
    
    return rows


def get_fund_flow_minute(code: str) -> list:
    """获取当日分钟级资金流向，带缓存"""
    # 缓存 key：money_flow_minute_{code}_{date}，TTL: 3分钟（盘中实时数据）
    today = datetime.now().strftime("%Y%m%d")
    cache_key = f"money_flow_minute_{code}_{today}"
    cached = get_cache(cache_key, ttl=180)  # 3分钟
    if cached is not None:
        logger.debug(f"资金流分钟缓存命中: {code}")
        return cached
    
    # 缓存未命中，请求东财
    secid = em_secid(code)
    url = "https://push2.eastmoney.com/api/qt/stock/fflow/kline/get"
    params = {
        "secid": secid,
        "klt": "1",
        "fields1": "f1,f2,f3,f7",
        "fields2": "f51,f52,f53,f54,f55,f56,f57",
    }
    headers = {
        "User-Agent": UA,
        "Referer": "https://quote.eastmoney.com/",
        "Origin": "https://quote.eastmoney.com",
    }
    try:
        r = em_get(url, params=params, headers=headers, timeout=10)
        d = r.json()
    except Exception as e:
        logger.warning(f"分钟资金流请求失败: {e}")
        return []

    rows = []
    for line in (d.get("data") or {}).get("klines") or []:
        parts = line.split(",")
        if len(parts) >= 6:
            # 东财返回顺序: 时间, 主力净流入, 小单净流入, 中单净流入, 大单净流入, 超大单净流入
            rows.append({
                "time": parts[0],
                "main_net": float(parts[1]),      # 主力净流入
                "small_net": float(parts[2]),     # 小单净流入
                "mid_net": float(parts[3]),       # 中单净流入
                "large_net": float(parts[4]),     # 大单净流入
                "super_net": float(parts[5]),     # 超大单净流入
            })
    
    # 写入缓存
    if rows:
        set_cache(cache_key, rows)
        logger.debug(f"资金流分钟已缓存: {code} ({len(rows)} 条)")
    
    return rows


def _r2(v):
    """四舍五入到 2 位，None 透传（避免 round(None) 抛异常）"""
    return None if v is None else round(float(v), 2)


def _same_side_avg_price(pairs: list, side: str):
    """
    对「同向」资金流做金额加权平均价。

    pairs: [(净流入额, 当日价格), ...]
    side : 'buy'  → 只取净流入 > 0 的日子
           'sell' → 只取净流入 < 0 的日子

    返回 (加权均价 or None, 该方向总额 or 0.0, 天数)
    """
    if side == 'buy':
        sel = [(a, p) for a, p in pairs if a > 0]
    else:
        sel = [(abs(a), p) for a, p in pairs if a < 0]

    if not sel:
        return None, 0.0, 0

    total = sum(a for a, _ in sel)
    if total <= 0:
        return None, 0.0, 0

    return sum(a * p for a, p in sel) / total, total, len(sel)


def _rolling_cost_series(flow_all: list, closes_all: list, dates_all: list,
                         window: int = 20, max_points: int = 60) -> dict:
    """
    滚动计算「主力成本 / 散户成本」的时间序列（供折线图使用）。

    对每个交易日 t，回看 window 天：
      · 主力成本 = 该窗口内「主力净买入日」按金额加权的成交均价
      · 散户成本 = 该窗口内「散户净买入日」按金额加权的成交均价
    窗口内该方向从未发生 → 该点为 None，前端连线断开（不假装有值）。

    为什么要用「净买入日」而不是全部交易日：
      净流入有正有负，混在一起加权时分母会被正负抵消（甚至为 0），
      结果会出现 0 元或负数价格。只取同向日才有明确含义。
    """
    total = len(flow_all)
    if total < window or len(closes_all) < window:
        return {"dates": [], "inst": [], "retail": [], "price": []}

    start = max(window - 1, total - max_points)
    out_dates, out_inst, out_retail, out_price = [], [], [], []

    for t in range(start, total):
        seg_flow = flow_all[t - window + 1: t + 1]
        seg_close = closes_all[t - window + 1: t + 1]
        if len(seg_flow) != window or len(seg_close) != window:
            continue

        inst_pairs = [(d["super_net"] + d["large_net"], seg_close[i])
                      for i, d in enumerate(seg_flow)]
        ret_pairs = [(d["mid_net"] + d["small_net"], seg_close[i])
                     for i, d in enumerate(seg_flow)]

        i_buy, _, _ = _same_side_avg_price(inst_pairs, 'buy')
        r_buy, _, _ = _same_side_avg_price(ret_pairs, 'buy')

        out_dates.append(dates_all[t] if t < len(dates_all) else f"T{t}")
        out_inst.append(_r2(i_buy))
        out_retail.append(_r2(r_buy))
        out_price.append(round(float(seg_close[-1]), 2))

    return {"dates": out_dates, "inst": out_inst,
            "retail": out_retail, "price": out_price}


def calc_cost_analysis(fund_flow: list, kline_data: dict) -> dict:
    """
    近20日 主力 / 散户 的「净买入均价」与「净卖出均价」。

    ══ 本函数修正了三个历史缺陷 ══════════════════════════════════

    1) 价格索引错位
       原实现用 kline_data["close"][0..19] —— 即 120 天前的**最早 20 天**价格，
       去加权最近 20 天的资金流（recent_closes 变量算了却从未被使用）。
       实测贵州茅台偏差 105.26 元（7.6%）。
       现改为：资金流与价格严格取同一时间轴的末尾 N 条。

    2) 混向加权导致结果失控
       原实现把净流入 > 0 与 < 0 的日子混在一起加权，于是
         · 分母为 0 时返回 cost=0（页面显示 0.00 元）
         · 分子为负时算出**负数价格**
       20 天里有买有卖是常态，这两种情况都会真实发生。
       现改为只对同向资金流分别加权 → 得到「买入均价 / 卖出均价」。

    3) 主力成本 ≡ 散户成本（数学恒等）
       因「散户净流入 = -主力净流入」恒成立，原公式下
         散户成本 = Σ(-M_i×P_i)/Σ(-M_i) = Σ(M_i×P_i)/Σ(M_i) = 主力成本
       两个数永远相等，指标毫无区分能力。
       现改为给出「买入均价 / 卖出均价」两个方向独立的价格。

    ══ 口径说明（重要，前端标签已同步） ══════════════════════════

    · 「净买入均价」= 区间内所有**净买入日**的成交均价（按金额加权）。
      它**不是持仓成本** —— 区间之前建的底仓不参与计算。
      所以不要用它推断主力的真实盈亏，只看「买卖价差」方向。
    · 某方向在区间内未发生（例如 20 天全是净卖出）→ 对应价格为 None，
      前端显示「—」。
    · 由于散户净流入 = -主力净流入，散户的「买入均价」在数值上等于
      主力的「卖出均价」，这是资金流的镜像关系，不是 bug。
    """
    if not fund_flow or not kline_data:
        return {}

    closes_raw = kline_data.get("close") or []
    dates_raw = kline_data.get("dates") or []
    if not closes_raw:
        return {}

    # 【修正点1】资金流与价格先按同一时间轴对齐到等长，再取末尾 N 条
    L = min(len(fund_flow), len(closes_raw))
    if L <= 0:
        return {}
    flow_all = fund_flow[-L:]
    closes_al = closes_raw[-L:]
    dates_al = dates_raw[-L:] if len(dates_raw) >= L else list(dates_raw)

    n = min(20, L)
    recent_flow = flow_all[-n:]
    recent_closes = closes_al[-n:]
    recent_dates = dates_al[-n:] if len(dates_al) >= n else list(dates_al)

    # 逐日配对：价格与资金流严格一一对应
    inst_pairs = [(d["super_net"] + d["large_net"], recent_closes[i])
                  for i, d in enumerate(recent_flow)]
    ret_pairs = [(d["mid_net"] + d["small_net"], recent_closes[i])
                 for i, d in enumerate(recent_flow)]

    # 【修正点2】同向加权，得到买入/卖出两条独立均价
    i_buy_p, i_buy_amt, i_buy_n = _same_side_avg_price(inst_pairs, 'buy')
    i_sell_p, i_sell_amt, i_sell_n = _same_side_avg_price(inst_pairs, 'sell')
    r_buy_p, r_buy_amt, r_buy_n = _same_side_avg_price(ret_pairs, 'buy')
    r_sell_p, r_sell_amt, r_sell_n = _same_side_avg_price(ret_pairs, 'sell')

    inst_net = sum(a for a, _ in inst_pairs)
    ret_net = sum(a for a, _ in ret_pairs)
    current_price = round(float(recent_closes[-1]), 2)

    # 派生：买卖价差（>0 说明在更高的价位卖出，即高抛低吸做对了）
    inst_spread = (round(i_sell_p - i_buy_p, 2)
                   if (i_buy_p is not None and i_sell_p is not None) else None)
    # 派生：现价相对主力净买入均价的涨跌幅
    inst_vs_price = (round((current_price / i_buy_p - 1) * 100, 2)
                     if (i_buy_p and i_buy_p > 0) else None)

    # 每日累计净流入（趋势图）
    daily_main_cumsum, daily_small_cumsum = [], []
    cum_main = cum_small = 0.0
    for d in recent_flow:
        cum_main += d["main_net"]
        cum_small += d["small_net"] + d["mid_net"]
        daily_main_cumsum.append(cum_main)
        daily_small_cumsum.append(cum_small)

    # 成本走势序列（滚动20日，最近60个点，供折线图）
    cost_series = _rolling_cost_series(flow_all, closes_al, dates_al,
                                       window=20, max_points=60)

    return {
        "recent_20d": {
            "days": n,
            "date_start": recent_dates[0] if recent_dates else None,
            "date_end": recent_dates[-1] if recent_dates else None,
            "current_price": current_price,

            # ── 主力（超大单 + 大单）──
            "inst_buy_price": _r2(i_buy_p),
            "inst_buy_amount": _r2(i_buy_amt),
            "inst_buy_days": i_buy_n,
            "inst_sell_price": _r2(i_sell_p),
            "inst_sell_amount": _r2(-i_sell_amt),     # 负数表示净卖出
            "inst_sell_days": i_sell_n,
            "inst_net": _r2(inst_net),
            "inst_spread": inst_spread,                # 卖出均价 - 买入均价
            "inst_vs_price": inst_vs_price,            # 现价相对买入均价 %

            # ── 散户（中单 + 小单，与主力镜像）──
            "retail_buy_price": _r2(r_buy_p),
            "retail_buy_amount": _r2(r_buy_amt),
            "retail_buy_days": r_buy_n,
            "retail_sell_price": _r2(r_sell_p),
            "retail_sell_amount": _r2(-r_sell_amt),
            "retail_sell_days": r_sell_n,
            "retail_net": _r2(ret_net),

            # ── 兼容旧字段（前端已改用新字段，保留以免其他调用方报错）──
            "total_institutional": _r2(inst_net),
            "total_retail": _r2(ret_net),
            "institutional_cost": _r2(i_buy_p),
            "retail_cost": _r2(r_buy_p),
        },
        "daily_cumsum": {
            "dates": recent_dates,
            "institutional": [round(v / 1e4, 2) for v in daily_main_cumsum],  # 万元
            "retail": [round(v / 1e4, 2) for v in daily_small_cumsum],        # 万元
        },
        "daily_flow": {
            "dates": recent_dates,
            "institutional": [round((d["super_net"] + d["large_net"]) / 1e4, 2) for d in recent_flow],
            "retail": [round((d["mid_net"] + d["small_net"]) / 1e4, 2) for d in recent_flow],
        },
        # ── 成本走势（滚动20日，折线图用）──
        "cost_series": cost_series,
    }


def calc_ma(closes: list, period: int) -> list:
    """计算移动平均线"""
    ma = []
    for i in range(len(closes)):
        if i < period - 1:
            ma.append(None)
        else:
            ma.append(round(sum(closes[i - period + 1:i + 1]) / period, 2))
    return ma


# ═══════════════════════════════════════════════════════════════
#  API 端点
# ═══════════════════════════════════════════════════════════════

@router.get("/analysis")
def get_money_flow_analysis(
    code: str = Query(..., description="6位股票代码"),
    refresh: int = Query(0, description="是否强制刷新缓存，1=强制刷新")
):
    """
    获取资金流向分析数据
    
    返回：
    - chart: K线数据（含MA均线）
    - fund_flow: 120日资金流向（四档）
    - cost_analysis: 主力成本和散户成本分析
    - realtime_flow: 当日分钟级资金流（如果有交易数据）
    - error: 错误信息（如果有）
    - warning: 警告信息（如果有）
    """
    try:
        warning = None
        
        # 如果请求强制刷新，清除该股票的缓存
        if refresh == 1:
            from app.core.cache import clear_cache
            clear_cache(f"money_flow_daily_{code}")
            clear_cache(f"money_flow_minute_{code}")
            logger.info(f"已清除资金流缓存: {code}")
        
        # 1. 获取K线数据
        kline_data = get_kline_data(code, days=120)
        if not kline_data:
            return {"error": "无法获取K线数据，可能是东财API被封锁，请稍后重试"}

        # 2. 获取120日资金流向
        fund_flow = get_fund_flow_120d(code)
        if not fund_flow:
            return {"error": "无法获取资金流向数据，可能是东财API被封锁，请稍后重试"}

        # 3. 计算成本分析
        cost_analysis = calc_cost_analysis(fund_flow, kline_data)

        # 4. 计算MA均线
        closes = kline_data["close"]
        kline_data["ma5"] = calc_ma(closes, 5)
        kline_data["ma10"] = calc_ma(closes, 10)
        kline_data["ma20"] = calc_ma(closes, 20)
        kline_data["ma60"] = calc_ma(closes, 60)

        # 5. 获取当日分钟级资金流（可选）
        realtime_flow = []
        try:
            realtime_flow = get_fund_flow_minute(code)
        except Exception as e:
            warning = "分钟级资金流获取失败，可能非交易时间"
            logger.warning(f"分钟资金流获取失败: {e}")

        # 6. 计算今日资金流汇总
        today_flow = {}
        if realtime_flow:
            today_main = sum(d["main_net"] for d in realtime_flow)
            today_small = sum(d["small_net"] + d["mid_net"] for d in realtime_flow)
            today_large = sum(d["large_net"] + d["super_net"] for d in realtime_flow)
            today_flow = {
                "total_main": round(today_main / 1e4, 2),  # 万元
                "total_retail": round(today_small / 1e4, 2),
                "total_institutional": round(today_large / 1e4, 2),
            }

        result = {
            "code": code,
            "chart": kline_data,
            "fund_flow": fund_flow,
            "cost_analysis": cost_analysis,
            "realtime_flow": realtime_flow[-60:] if realtime_flow else [],  # 只返回最近60分钟
            "today_flow": today_flow,
        }
        
        if warning:
            result["warning"] = warning
            
        return result

    except Exception as e:
        logger.exception(f"资金流向分析失败: {code}")
        return {"error": f"数据获取失败: {str(e)}，可能是东财API被封锁，请稍后重试"}


@router.get("/realtime")
def get_realtime_fund_flow(code: str = Query(..., description="6位股票代码")):
    """获取当日分钟级资金流向"""
    try:
        flow = get_fund_flow_minute(code)
        return {"code": code, "flow": flow}
    except Exception as e:
        logger.exception(f"分钟资金流获取失败: {code}")
        return {"error": str(e)}


@router.get("/daily")
def get_daily_fund_flow(
    code: str = Query(..., description="6位股票代码"),
    days: int = Query(120, description="天数", ge=1, le=120)
):
    """获取日级资金流向"""
    try:
        flow = get_fund_flow_120d(code)
        return {"code": code, "flow": flow[-days:]}
    except Exception as e:
        logger.exception(f"日资金流获取失败: {code}")
        return {"error": str(e)}
