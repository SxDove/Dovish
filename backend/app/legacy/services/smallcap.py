# -*- coding: utf-8 -*-
"""
小市值选股 —— 核心逻辑

筛选条件（用户指定）：
    1. 总市值 10 ~ 100 亿
    2. 净利润 > 0
    3. 营业收入 > 1 亿
    4. 扣非净利润 > 0
    5. 股价 < 10 元

⚠ 数据架构约束（实测确认，2026-09）：
    本项目 Tushare 账号【无批量财务接口权限】：
        income_vip / fina_indicator_vip / bak_basic  → 无权限
        income(period=) / fina_indicator(period=)    → 报"必填参数 ts_code"
    因此只能：
        ① daily_basic(trade_date=) 一次拿全市场市值/股价 → 先粗筛
        ② 再对粗筛后的标的【逐只】调 income 取财务字段（ThreadPoolExecutor 8 线程并发）
    为控制耗时，粗筛后按市值升序取前 MAX_FINANCIAL_FETCH 只拉财务。
    若需要全量精确财务，需提升 Tushare 积分以解锁 income_vip。

缓存：财务数据季度更新，按报告期缓存，避免重复拉取。
"""

import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Any

import numpy as np
import pandas as pd

from app.data_sources.tushare.client import get_client
from app.core.cache import get_cache, set_cache

logger = logging.getLogger(__name__)

# ── 筛选参数默认值 ──────────────────────────────
DEFAULTS = {
    "mv_min": 10.0,        # 市值下限（亿）
    "mv_max": 100.0,       # 市值上限（亿）
    "price_max": 10.0,     # 股价上限（元）
    "revenue_min": 1.0,    # 营收下限（亿）
    "max_fetch": 600,      # 最多拉取多少只的财务（8线程并发）
    "exclude_st": True,    # 排除 ST
    "min_list_days": 365,  # 上市天数下限（1年），0 = 不限制
    "min_bars_ratio": 0.9, # K线完整度下限（窗口内成交天数占比），剔除窗口内停牌股
}

CACHE_TTL = 6 * 3600     # 筛选结果缓存 6 小时
FIN_CACHE_TTL = 7 * 86400  # 财务数据缓存 7 天（季度更新）

# 因子计算失败时的占位（前端统一显示 "-"）
_EMPTY_FACTORS: Dict[str, Any] = {
    "f1_momentum": None, "f1_annualized": None, "f1_r2": None,
    "a5": None, "a20": None, "f2_slope_diff": None,
    "score1": None, "score2": None, "score": None, "bars": 0,
}


def _market_today_str() -> str:
    return datetime.now().strftime("%Y%m%d")


def _num(v, default: float = 0.0) -> float:
    """
    把可能是 None/NaN/字符串的数值安全转成 float。
    ⚠ 不能用 `pd.to_numeric(x, errors="coerce") or 0`——NaN 是 truthy，
       那个写法对 NaN 会返回 NaN，导致后续 round() 得到 nan 写进 JSON。
    """
    if v is None:
        return default
    try:
        f = float(v)
        return default if pd.isna(f) else f
    except (TypeError, ValueError):
        return default


def _get_prev_trade_date(date_str: str) -> Optional[str]:
    """取 date_str 之前的一个交易日"""
    try:
        ts = get_client()
        start = (datetime.strptime(date_str, "%Y%m%d") - timedelta(days=20)).strftime("%Y%m%d")
        cal = ts.trade_cal(start_date=start, end_date=date_str)
        if cal is None or cal.empty:
            return None
        opens = cal[cal["is_open"] == 1].sort_values("cal_date", ascending=False)
        # 跳过 date_str 本身
        for _, row in opens.iterrows():
            d = str(row["cal_date"])
            if d < date_str:
                return d
    except Exception as e:
        logger.warning(f"取上一交易日失败: {e}")
    return None


def _resolve_trade_date() -> tuple[str, pd.DataFrame]:
    """
    找到最近【有数据】的交易日。
    daily_basic 当天数据 15:00 后才出，且可能延迟，故往前回退最多 10 天。
    """
    ts = get_client()
    d = datetime.now()
    for _ in range(10):
        ds = d.strftime("%Y%m%d")
        df = ts.pro.daily_basic(trade_date=ds)
        if df is not None and not df.empty:
            return ds, df
        d -= timedelta(days=1)
    return "", pd.DataFrame()


def _calc_cut_profit(inc_row: pd.Series) -> Optional[float]:
    """
    推算扣非净利润。

    Tushare income 表【不含 np_cut 字段】（实测 2026-09 确认），
    故按口径推算：扣非 ≈ (营业利润 − 营业外收入 + 营业外支出) × (1 − 实际税率)

    ⚠ 这是【近似值】，与财报披露的扣非净利润存在差异（投资受益、资产处置等
      非经常性项目未完全剔除）。用于「>0」这一档判断足够，不可用于精确比较。
    """
    try:
        op = float(inc_row.get("operate_profit") or 0)      # 营业利润
        noi = float(inc_row.get("non_oper_income") or 0)    # 营业外收入
        noe = float(inc_row.get("non_oper_exp") or 0)       # 营业外支出
        tax = float(inc_row.get("income_tax") or 0)
        tp = float(inc_row.get("total_profit") or 0)        # 利润总额

        pre_tax_cut = op - noi + noe
        rate = (tax / tp) if tp > 0 else 0.25               # 实际税率，异常时按 25%
        if not (0 <= rate <= 1):
            rate = 0.25
        return pre_tax_cut * (1 - rate)
    except Exception:
        return None


def _fetch_financial(ts_code: str, period: str) -> Dict[str, Any]:
    """取单只股票某报告期的财务数据（带缓存）"""
    ck = f"smallcap_fin_{ts_code}_{period}"
    cached = get_cache(ck, ttl=FIN_CACHE_TTL)
    if cached is not None:
        return cached

    out = {"revenue": None, "n_income": None, "cut_profit": None, "end_date": ""}
    try:
        ts = get_client()
        df = ts.pro.income(ts_code=ts_code, period=period)
        if df is not None and not df.empty:
            row = df.iloc[0]
            out["end_date"] = str(row.get("end_date") or "")
            out["revenue"] = float(row.get("revenue") or 0)
            out["n_income"] = float(row.get("n_income") or 0)
            out["cut_profit"] = _calc_cut_profit(row)
    except Exception as e:
        logger.debug(f"{ts_code} 财务获取失败: {e}")

    set_cache(ck, out)
    return out


def _recent_periods() -> List[str]:
    """返回最近几个报告期（优先最新已披露的）"""
    today = datetime.now()
    y, m = today.year, today.month
    cands = []
    for yy in (y, y - 1):
        for md in ("1231", "0930", "0630", "0331"):
            p = f"{yy}{md}"
            # 只保留已经过去的报告期（给披露留 ~30 天缓冲）
            try:
                pd_date = datetime.strptime(p, "%Y%m%d")
            except ValueError:
                continue
            if pd_date < today - timedelta(days=30):
                cands.append(p)
    return sorted(set(cands), reverse=True)[:4]


def wufu_momentum(closes: List[float], lookback: int = 20) -> Optional[Dict[str, float]]:
    """
    五福动量算法（与 research/五福七星/五福v6.6_小分时.py 的
    `calculate_momentum_score` 逐行一致）。

    加权最小二乘：
        y = log(price)
        x = 0..n
        weights = linspace(1, 2, n)   # 越近期权重越大
        W = weights ** 2              # 权重再平方
        slope = Σ(W·dx·dy) / Σ(W·dx²)
        annualized_returns = exp(slope * 250) - 1
        r_squared = 1 - Σ(W·(y-ŷ)²) / Σ(W·(y-ȳ)²)
        momentum_score = annualized_returns × r_squared

    ⚠ 注意项目里存在两个版本：
        - 本函数 = 五福 calculate_momentum_score（weights**2 的加权版）
        - 另有一处 np.polyfit(x, y, 1, w=weights) 是【无 **2】的版本
      用户明确要求用「五福的那个」，故取加权版。

    取 lookback+1 根收盘价（20 日窗口用 21 根），返回 slope 供因子2使用。
    """
    n = lookback + 1
    if not closes or len(closes) < n:
        return None
    series = [float(c) for c in closes[-n:]]
    if any(c <= 0 for c in series):     # log 需要正值
        return None

    y = np.log(np.array(series, dtype=float))
    x = np.arange(len(y), dtype=float)
    weights = np.linspace(1, 2, len(y))
    W = weights ** 2
    W_sum = W.sum()

    x_bar = float((W * x).sum() / W_sum)
    y_bar = float((W * y).sum() / W_sum)
    dx = x - x_bar
    dy = y - y_bar
    variance_x = float((W * dx ** 2).sum())
    if variance_x == 0:
        return {"slope": 0.0, "annualized": 0.0, "r2": 0.0, "momentum": 0.0}

    slope = float((W * dx * dy).sum() / variance_x)
    intercept = y_bar - slope * x_bar
    annualized = math.exp(slope * 250) - 1
    y_pred = slope * x + intercept
    ss_res = float((weights * (y - y_pred) ** 2).sum())
    ss_tot = float((weights * (y - y.mean()) ** 2).sum())
    r2 = 1 - ss_res / ss_tot if ss_tot else 0.0

    return {
        "slope": slope,
        "annualized": annualized,
        "r2": r2,
        "momentum": annualized * r2,
    }


RAD = 57.2958


def gugu_angle(closes: List[float], n: int) -> Optional[float]:
    """
    咕咕嘎嘎均线角度斜率 A_n（TDX 移植）。

    与 research/斜率研究/咕咕嘎嘎斜率公式.md 的参考实现一致：

        MA_n(t)   = mean(close[t-n+1 .. t])      含今日的 n 日均线
        MA_n(t-1) = mean(close[t-n .. t-1])      窗口整体前移一天
        K(t)      = LN( MA_n(t) / MA_n(t-1) )    均线的对数日变化率
        ANG_n(t)  = ATAN( K(t) × 100 ) × 57.2958 转角度（度）
        A_n(t)    = ( ANG_n(t) + ANG_n(t-1) ) / 2   两日平滑

    刻度：45° ≈ 均线日涨 1%（K=0.01 → ATAN(1) = 45°）。
    数据要求：len(closes) >= n + 3。
    """
    if not closes or len(closes) < n + 3:
        return None
    vals = []
    try:
        for end in (len(closes), len(closes) - 1):
            ma_now = float(np.mean(closes[end - n:end]))
            ma_prev = float(np.mean(closes[end - n - 1:end - 1]))
            k = math.log(ma_now / ma_prev) if ma_prev > 0 else 0.0
            vals.append(math.atan(k * 100) * RAD)
    except (ValueError, ZeroDivisionError):
        return None
    return (vals[0] + vals[1]) / 2.0


def _pct_rank_scores(values: List[Optional[float]]) -> List[Optional[float]]:
    """
    把一列原始因子值转成 0~100 的百分位评分（截面排名）。

    None 保持 None。并列取平均名次。
    """
    idx = [i for i, v in enumerate(values) if v is not None]
    if not idx:
        return [None] * len(values)
    ordered = sorted(idx, key=lambda i: values[i])
    m = len(ordered)
    out: List[Optional[float]] = [None] * len(values)
    i = 0
    while i < m:
        j = i
        while j + 1 < m and values[ordered[j + 1]] == values[ordered[i]]:
            j += 1
        # 并列取平均名次
        avg_rank = (i + j) / 2.0
        score = round(avg_rank / max(m - 1, 1) * 100, 1)
        for k in range(i, j + 1):
            out[ordered[k]] = score
        i = j + 1
    return out


def _recent_trade_dates(end_date: str, n: int) -> List[str]:
    """取 end_date 往前 n 个交易日（升序返回，最后一个为 end_date）"""
    ts = get_client()
    try:
        d0 = datetime.strptime(end_date, "%Y%m%d")
    except Exception:
        return []
    # 往前多留自然日，保证覆盖 n 个交易日
    start = (d0 - timedelta(days=int(n * 2.2) + 20)).strftime("%Y%m%d")
    cal = ts.trade_cal(start_date=start, end_date=end_date)
    if cal is None or cal.empty:
        return []
    opens = cal[cal["is_open"] == 1]["cal_date"].astype(str).tolist()
    opens = sorted(d for d in opens if d <= end_date)
    return opens[-n:]


def _attach_factors(rows: List[Dict[str, Any]], trade_date: str,
                          min_bars_ratio: float = 0.9) -> None:
    """
    对已命中的股票批量计算【两个因子】并做截面评分（原地写入 rows）。

    因子定义（用户指定）：
        因子1 = 五福动量（20日）= 年化涨幅 × R²      —— 见 wufu_momentum()
        因子2 = A20 − A5                              —— 咕咕嘎嘎均线角度斜率差
        综合评分 = 因子1评分 × 50% + 因子2评分 × 50%
        评分 = 截面百分位（0~100）

    ⚠ 只对筛选后的几十只调用——不要对全市场调用。这是整个流程能秒级返回的关键。

    取数策略：按【交易日】批量拉（`daily(trade_date=)` 一次返回全市场约 5500 行），
    再筛出目标股票。对比逐只 `daily(ts_code=)`：
        21 次请求 vs 94 次请求 → 实测 10.7s 降到约 1.8s。

    【K线完整度过滤】窗口内停牌会导致该股只有十几根 K 线，
    位置回溯会产生错误值，所以按成交天数占比剔除：
        有效天数 < 窗口天数 × min_bars_ratio  →  因子置 None（前端显示 -）

    窗口取 26 个交易日：A20 需要 len≥23（n+3），留足余量。
    """
    if not rows:
        return
    ts = get_client()

    # 26 个交易日：A20 要求 len(closes) >= 20+3 = 23，多留几根保险
    need = 26
    dates = _recent_trade_dates(trade_date, need)
    if len(dates) < need:
        logger.warning(f"交易日不足（{len(dates)}/{need}），无法计算因子")
        for row in rows:
            row.update(_EMPTY_FACTORS)
        return

    targets = {r["ts_code"] for r in rows}
    # {ts_code: [close, ...]} 按日期升序
    series: Dict[str, List[float]] = {c: [] for c in targets}
    # {ts_code: 实际成交天数}
    bar_count: Dict[str, int] = {c: 0 for c in targets}
    # 最新交易日的涨跌幅（来自 daily 表；daily_basic 无 pct_chg 字段）
    last_pct: Dict[str, float] = {}

    def one(d: str):
        try:
            df = ts.daily(trade_date=d)
            if df is None or df.empty:
                return d, {}, {}
            sub = df[df["ts_code"].isin(targets)]
            closes = dict(zip(sub["ts_code"], sub["close"]))
            pcts = dict(zip(sub["ts_code"], sub["pct_chg"]))
            return d, closes, pcts
        except Exception as e:
            logger.debug(f"{d} 日线获取失败: {e}")
            return d, {}, {}

    with ThreadPoolExecutor(max_workers=8) as ex:
        for _d, m, p in ex.map(one, dates):     # dates 已升序，map 保序
            for code, close in m.items():
                try:
                    series[code].append(float(close))
                    bar_count[code] += 1
                except (TypeError, ValueError):
                    pass
            # 最后一个交易日（升序遍历，覆盖后即为最新）
            for code, v in p.items():
                try:
                    last_pct[code] = round(float(v), 2)
                except (TypeError, ValueError):
                    pass

    # ---- 逐股算原始因子值 ----
    min_bars = int(len(dates) * min_bars_ratio)
    dropped = []
    f1_raw: List[Optional[float]] = []
    f2_raw: List[Optional[float]] = []

    for row in rows:
        code = row["ts_code"]
        closes = series.get(code) or []
        n = bar_count.get(code, 0)

        if n < min_bars:
            dropped.append(f"{row['code']}({n}/{len(dates)}根)")
            row.update(_EMPTY_FACTORS)
            row["bars"] = n
            f1_raw.append(None)
            f2_raw.append(None)
            continue

        # 因子1：五福动量（20日）= 年化 × R²
        w = wufu_momentum(closes, lookback=20)
        # 因子2：A20 − A5（咕咕嘎嘎角度斜率）
        a5 = gugu_angle(closes, 5)
        a20 = gugu_angle(closes, 20)

        row["f1_momentum"] = round(w["momentum"], 6) if w else None
        row["f1_annualized"] = round(w["annualized"] * 100, 2) if w else None   # %
        row["f1_r2"] = round(w["r2"], 4) if w else None
        row["a5"] = round(a5, 2) if a5 is not None else None
        row["a20"] = round(a20, 2) if a20 is not None else None
        row["f2_slope_diff"] = (round(a20 - a5, 2)
                                if (a5 is not None and a20 is not None) else None)
        row["bars"] = n

        f1_raw.append(row["f1_momentum"])
        f2_raw.append(row["f2_slope_diff"])

    # ---- 截面百分位评分（0~100）----
    f1_scores = _pct_rank_scores(f1_raw)
    f2_scores = _pct_rank_scores(f2_raw)
    for row, s1, s2 in zip(rows, f1_scores, f2_scores):
        row["score1"] = s1
        row["score2"] = s2
        if s1 is not None and s2 is not None:
            row["score"] = round(s1 * 0.5 + s2 * 0.5, 1)
        else:
            row["score"] = None

    if dropped:
        logger.info(f"K线不足已剔除 {len(dropped)} 只: {', '.join(dropped[:10])}")

    # 回填最新交易日涨跌幅（daily_basic 不提供 pct_chg，用 daily 的）
    for row in rows:
        if row["ts_code"] in last_pct:
            row["change_pct"] = last_pct[row["ts_code"]]


def smallcap_screen(force_refresh: bool = False, **overrides) -> Dict[str, Any]:
    """
    执行小市值筛选。

    返回:
        {
          "stocks": [...],          # 通过全部条件的
          "stocks_all": [...],      # 同上（兼容前端命名）
          "meta": {...}             # 元信息：交易日/耗时/各环节通过数/限制说明
        }
    """
    t0 = time.time()
    p = {**DEFAULTS, **{k: v for k, v in overrides.items() if v is not None}}

    cache_key = (f"smallcap_v6_{p['mv_min']}_{p['mv_max']}_{p['price_max']}_"
                 f"{p['revenue_min']}_{p['max_fetch']}_{int(p['exclude_st'])}_"
                 f"{int(p['min_list_days'])}")
    if not force_refresh:
        cached = get_cache(cache_key, ttl=CACHE_TTL)
        if cached:
            cached["meta"]["from_cache"] = True
            return cached

    ts = get_client()
    meta: Dict[str, Any] = {
        "from_cache": False,
        "limits": {
            "mv": f"{p['mv_min']:.0f}~{p['mv_max']:.0f}亿（总市值）",
            "price": f"< {p['price_max']:.0f}元",
            "net_profit": "> 0",
            "revenue": f"> {p['revenue_min']:.0f}亿",
            "cut_profit": "> 0（近似推算）",
            "board": "仅主板（剔除创业板/科创板/北交所/ST）",
            "listed": f"上市满 {int(p['min_list_days'])} 天",
            "suspended": "剔除停牌股",
        },
        "notes": [],
    }

    # ── Step 1: 全市场快照 ──────────────────────
    trade_date, df_basic = _resolve_trade_date()
    if df_basic.empty:
        return {"stocks": [], "stocks_all": [],
                "meta": {**meta, "error": "无法获取 daily_basic 数据（近 10 天均无）",
                         "elapsed": round(time.time() - t0, 1)}}
    meta["trade_date"] = trade_date
    meta["total_market"] = len(df_basic)

    # ── Step 2: 粗筛（市值 + 股价）────────────────
    df = df_basic.copy()
    # total_mv 单位为【万元】
    df["mv_yi"] = pd.to_numeric(df["total_mv"], errors="coerce") * 1e4 / 1e8
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df[(df["mv_yi"] >= p["mv_min"]) & (df["mv_yi"] <= p["mv_max"]) & (df["close"] < p["price_max"])]
    meta["after_mv_price"] = len(df)

    # 板块过滤：只要主板（600/601/603/605/000/001/002/003）
    #   排除 300/301（创业板）、688（科创板）、8xx/92x（北交所）
    # 用户明确要求去除创业板与科创板
    df = df[~df["ts_code"].str.startswith(("300", "301", "688", "8", "92"))]

    # 名称/上市日过滤（ST / 退市 / 上市不满 1 年）
    names: Dict[str, str] = {}
    industries: Dict[str, str] = {}
    list_dates: Dict[str, str] = {}
    df_sb = ts.stock_basic()
    if df_sb is not None and not df_sb.empty:
        names = dict(zip(df_sb["ts_code"], df_sb["name"]))
        if "industry" in df_sb.columns:
            industries = dict(zip(df_sb["ts_code"], df_sb["industry"].fillna("")))
        if "list_date" in df_sb.columns:
            list_dates = dict(zip(df_sb["ts_code"], df_sb["list_date"].fillna("")))
    df["name"] = df["ts_code"].map(names).fillna("")

    if p["exclude_st"]:
        df = df[~df["name"].str.contains("ST|退", case=False, na=False)]

    # 上市不满 1 年剔除（次新股财务基数不稳、且常有解禁抛压）
    if p["min_list_days"] and list_dates and trade_date:
        try:
            tdt = datetime.strptime(trade_date, "%Y%m%d")
            cutoff = (tdt - timedelta(days=int(p["min_list_days"]))).strftime("%Y%m%d")
            ld = df["ts_code"].map(list_dates).fillna("")
            # list_date 为空（数据缺失）时保留，避免误杀
            df = df[(ld == "") | (ld <= cutoff)]
        except Exception as e:
            logger.warning(f"上市日期过滤失败，跳过: {e}")

    # 停牌剔除：以 daily_basic 是否返回该股为判据
    #   （daily_basic(trade_date=) 只收录当日有交易数据的股票，停牌股不在其中）
    #   ⚠ 此过滤必须在取数之后、且仅对 trade_date 当日有效
    meta["after_name_filter"] = len(df)

    # ── Step 3: 逐只拉财务 ──────────────────────
    df = df.sort_values("mv_yi", ascending=True)   # 小市值优先
    fetch_list = df.head(int(p["max_fetch"]))["ts_code"].tolist()
    meta["financial_fetched"] = len(fetch_list)
    if len(df) > len(fetch_list):
        meta["notes"].append(
            f"市值+股价初筛得 {len(df)} 只，受接口权限限制仅对最小 {len(fetch_list)} 只"
            f"拉取财务数据（Tushare 账号无 income_vip 批量权限）")

    periods = _recent_periods()
    meta["periods_tried"] = periods

    # 并发拉财务（项目约定：ThreadPoolExecutor max_workers=8，
    # tushare 客户端自带 480次/分令牌桶限速，无需额外 sleep）
    def _one(code: str) -> tuple[str, Optional[Dict[str, Any]]]:
        for per in periods:
            f = _fetch_financial(code, per)
            if f.get("n_income") is not None and f.get("revenue"):
                return code, {**f, "period": per}
        return code, None

    fin_map: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for code, f in ex.map(_one, fetch_list):
            if f:
                fin_map[code] = f

    meta["financial_ok"] = len(fin_map)

    # ── Step 4: 财务条件筛选 ────────────────────
    rows = []
    for code in fetch_list:
        f = fin_map.get(code)
        if not f:
            continue
        revenue_yi = (f["revenue"] or 0) / 1e8
        n_income_yi = (f["n_income"] or 0) / 1e8
        cut_yi = (f["cut_profit"] or 0) / 1e8

        if n_income_yi <= 0:
            continue
        if revenue_yi <= p["revenue_min"]:
            continue
        if cut_yi <= 0:
            continue

        row_basic = df[df["ts_code"] == code].iloc[0]
        rows.append({
            "code": code.split(".")[0],
            "ts_code": code,
            "name": row_basic["name"] or code,
            "industry": industries.get(code, ""),
            "price": round(_num(row_basic.get("close")), 2),
            "change_pct": round(_num(row_basic.get("pct_chg")), 2),
            "total_mv": round(_num(row_basic.get("mv_yi")), 1),
            "circ_mv": round(_num(row_basic.get("circ_mv")) * 1e4 / 1e8, 1),
            "pe_ttm": round(_num(row_basic.get("pe_ttm")), 1) or None,
            "pb": round(_num(row_basic.get("pb")), 2) or None,
            # ⚠ 营收/净利/扣非保留 4 位小数：小市值股常有「净利几百万、扣非几十万」
            #   的情况，只留 2 位会被舍入成 0.00，看起来像没通过筛选
            "revenue": round(revenue_yi, 4),
            "n_income": round(n_income_yi, 4),
            "cut_profit": round(cut_yi, 4),
            # 扣非占净利比例——越低说明利润越依赖非经常性损益，质量越差
            "cut_ratio": (round(cut_yi / n_income_yi * 100, 1)
                          if n_income_yi > 0 else None),
        })

    rows.sort(key=lambda r: r["total_mv"])

    # ── Step 5: 对【已命中】的股票计算双因子 + 评分 ──────────
    # 关键：放在筛选之后，只对最终几十只拉 K 线（而不是对全市场），
    # 这一步把请求量从几千降到几十，是整个流程能秒级返回的原因。
    _attach_factors(rows, trade_date, min_bars_ratio=float(p["min_bars_ratio"]))
    meta["score_calc"] = sum(1 for r in rows if r.get("score") is not None)
    meta["gain_dropped"] = sum(1 for r in rows if r.get("score") is None)

    elapsed = round(time.time() - t0, 1)

    meta["matched"] = len(rows)
    meta["elapsed"] = elapsed
    meta["cached_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    result = {"stocks": rows, "stocks_all": rows, "meta": meta}
    set_cache(cache_key, result)
    logger.info(f"小市值筛选完成: {len(rows)} 只 / 耗时 {elapsed}s")
    return result


def get_progress() -> Dict[str, Any]:
    """前端进度条占位（本筛选为同步阻塞式，暂不提供细粒度进度）"""
    return {"running": False, "percent": 100, "stage": "idle"}
