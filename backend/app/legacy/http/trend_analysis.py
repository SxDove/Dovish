"""
趋势分析 API — 收盘后分析专用

GET /api/trend-analysis/stocks       → CANSLIM 候选股（评分≥3，从缓存读，不重算）
GET /api/trend-analysis/analysis     → 个股仓位风控 + K线指标 + CANSLIM 详情
"""

import json
import logging
import threading
from datetime import datetime, timedelta
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
from fastapi import APIRouter, Query

from app.core.paths import CACHE_DIR
from app.services.analytics.indicators import gugu_angle_series
from app.legacy.services.canslim import canslim_screen, _market_today_str, _calc_sector_rankings
from app.data_sources.tushare.client import get_client

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/trend-analysis", tags=["trend-analysis"])

# 缓存结构版本：chart 新增字段时 +1，旧缓存自动失效重算
CACHE_VERSION = 3  # v3: chart.ma1（1日线，K线五线 MA1/5/10/20/60）

# ═══════════════════════════════════════════════
#  后台计算基础件：无缓存的重活放守护线程，请求立即
#  返回 {"status":"computing"}，前端轮询直到缓存就绪
# ═══════════════════════════════════════════════
_BG_LOCK = threading.Lock()
_BG_TASKS: dict = {}  # key(如 "pool:20260904" / "analysis:600519") -> Thread


def _spawn_bg(key: str, fn, *args) -> bool:
    """启动后台任务；同 key 已在跑则不再启动。返回是否已有任务在跑(True=进行中/已启动)。"""
    with _BG_LOCK:
        t = _BG_TASKS.get(key)
        if t is not None and t.is_alive():
            return True
        th = threading.Thread(
            target=_bg_wrapper, args=(key, fn) + args, daemon=True, name=f"bg-{key[:32]}"
        )
        _BG_TASKS[key] = th
        th.start()
        return True


def _bg_wrapper(key: str, fn, *args):
    try:
        fn(*args)
    except Exception:
        logger.exception("后台计算失败: %s", key)
    finally:
        with _BG_LOCK:
            _BG_TASKS.pop(key, None)


# ═══════════════════════════════════════════════
#  Endpoint 1: 获取候选股列表（直接从缓存读）
# ═══════════════════════════════════════════════

@router.get("/stocks")
def get_trend_stocks(date: str = None):
    """读取 CANSLIM 缓存，返回评分 ≥ 3 的股票列表"""
    result = canslim_screen(date=date)
    # stocks_all 包含所有评分过的股票（含<5分）
    stocks_all = result.get("stocks_all", result.get("stocks", []))
    stocks = [s for s in stocks_all if s["score"] >= 3]
    stocks.sort(key=lambda x: x["score"], reverse=True)
    return {
        "stocks": stocks,
        "meta": {
            "total": len(stocks),
            "date": date or "",
        },
    }


# ═══════════════════════════════════════════════
#  Endpoint 2: 个股分析（风控 + K线 + CANSLIM）
# ═══════════════════════════════════════════════

@router.get("/analysis")
def get_trend_analysis(code: str = Query(..., description="6位股票代码")):
    """分析指定股票：仓位风控 + K线指标 + CANSLIM 详情。

    当天缓存命中 → 秒回；无缓存 → 启动后台线程计算，立即返回
    {"status": "computing"}，前端轮询本端点直到拿到完整数据。
    """
    today_str = datetime.now().strftime("%Y%m%d")
    cache_file = _SECTOR_POOL_CACHE_DIR / f"analysis_{code}_{today_str}.json"

    # ── 读缓存（命中秒回） ──
    if cache_file.exists():
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached = json.load(f)
            if cached.get("version") == CACHE_VERSION:
                logger.debug(f"分析缓存命中: {code} ({today_str})")
                return cached
            logger.info(f"分析缓存版本过期 {code}: v{cached.get('version')} → v{CACHE_VERSION}, 重算")
        except Exception:
            pass

    # ── 无缓存/版本过期：后台计算 ──
    _spawn_bg(f"analysis:{code}", _build_analysis, code, today_str)
    return {
        "status": "computing",
        "code": code,
        "message": "分析后台计算中，稍候自动刷新…",
    }


def _build_analysis(code: str, date_str: str) -> dict:
    """计算单只股票分析并写当天缓存（前台端点与股池预热共用）"""
    ts = get_client()

    # 1️⃣ 仓位风控（基于上证指数）
    position = _calc_position_sizing(ts)

    # 2️⃣ K线技术数据
    chart = _calc_chart_data(ts, code)

    # 3️⃣ 微观结构 + 震仓 + 六维形态识别
    micro = _calc_micro_analysis(ts, code)

    # 4️⃣ CANSLIM 详情（直接从缓存读）
    canslim_detail = _get_canslim_detail(code)

    result = {
        "version": CACHE_VERSION,
        "code": code,
        "position_sizing": position,
        "chart": chart,
        "micro_analysis": micro,
        "canslim": canslim_detail,
    }

    # ── 写缓存 ──
    try:
        cache_dir = _SECTOR_POOL_CACHE_DIR
        cache_dir.mkdir(parents=True, exist_ok=True)
        with open(cache_dir / f"analysis_{code}_{date_str}.json", "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, default=str)
    except Exception as e:
        logger.warning(f"分析缓存写入失败 {code}: {e}")

    return result


# ═══════════════════════════════════════════════
#  仓位风控四维度（从趋势.py 移植，tushare数据替代聚宽API）
# ═══════════════════════════════════════════════

def _calc_position_sizing(ts):
    """基于上证指数 000001.SH 日线计算仓位风控"""
    end = datetime.now()
    start = end - timedelta(days=180)

    df = ts.index_daily(
        ts_code="000001.SH",
        start_date=start.strftime("%Y%m%d"),
        end_date=end.strftime("%Y%m%d"),
    )
    if df is None or df.empty:
        return _default_position()

    df = df.sort_values("trade_date").reset_index(drop=True)
    close = df["close"].values.astype(float)
    high = df["high"].values.astype(float)
    low = df["low"].values.astype(float)
    volume = df["vol"].values.astype(float) if "vol" in df.columns else np.zeros_like(close)

    trend = _trend_strength(close)
    momentum = _momentum_fatigue(close, volume)
    vol_score, vol_coeff = _volatility_adjust(high, low, close)
    micro = _market_micro(volume)
    flight = _is_capital_flight(close, volume)

    total = trend + momentum + vol_score + micro
    ratio = (total / 100.0) * vol_coeff
    if flight:
        ratio = min(ratio, 0.3)
    ratio = max(0.0, min(1.0, ratio))

    return {
        "trend": {"score": trend, "max": 40},
        "momentum": {"score": momentum, "max": 30},
        "volatility": {"score": vol_score, "max": 20},
        "micro": {"score": micro, "max": 10},
        "position_ratio": round(ratio, 2),
        "max_positions": max(1, int(5 * ratio)),
    }


def _default_position():
    return {
        "trend": {"score": 20, "max": 40},
        "momentum": {"score": 15, "max": 30},
        "volatility": {"score": 10, "max": 20},
        "micro": {"score": 5, "max": 10},
        "position_ratio": 0.5,
        "max_positions": 2,
    }


# ── 趋势强度 (0-40) ──────────────────────────

def _trend_strength(close):
    if len(close) < 60:
        return 20

    ma3 = float(np.mean(close[-3:]))
    ma10 = float(np.mean(close[-10:]))
    ma20 = float(np.mean(close[-20:]))
    ma60 = float(np.mean(close[-60:]))
    current = float(close[-1])

    bull_score = 0
    if ma3 > ma10 > ma20 > ma60:
        bull_score = 30
    elif ma3 > ma10 > ma20:
        bull_score = 20
    elif ma10 > ma20:
        bull_score = 10

    ma20_prev = float(np.mean(close[-25:-5]))
    ma20_slope = (ma20 - ma20_prev) / ma20_prev * 100 if ma20_prev > 0 else 0
    slope_score = max(0, min(20, (ma20_slope + 2) * 5))

    bias_20 = (current - ma20) / ma20 * 100
    if bias_20 > 5:
        bias_score = max(0, 15 - (bias_20 - 5) * 3)
    elif bias_20 < -5:
        bias_score = min(20, abs(bias_20) * 2)
    else:
        bias_score = 15

    return int(bull_score + slope_score + bias_score)


# ── 工具: RSI / EMA ─────────────────────────

def _rsi_series(close, window=14):
    diff = np.diff(close)
    gains = np.where(diff > 0, diff, 0)
    losses = np.where(diff < 0, -diff, 0)

    avg_gain = np.zeros_like(close)
    avg_loss = np.zeros_like(close)
    if len(close) > window:
        avg_gain[window] = float(np.mean(gains[:window]))
        avg_loss[window] = float(np.mean(losses[:window]))
        for i in range(window + 1, len(close)):
            avg_gain[i] = (avg_gain[i - 1] * (window - 1) + gains[i - 1]) / window
            avg_loss[i] = (avg_loss[i - 1] * (window - 1) + losses[i - 1]) / window

    rs = avg_gain / (avg_loss + 1e-8)
    return 100 - (100 / (1 + rs))


def _ema(series, period):
    result = np.zeros_like(series)
    result[0] = series[0]
    multiplier = 2.0 / (period + 1)
    for i in range(1, len(series)):
        result[i] = (series[i] - result[i - 1]) * multiplier + result[i - 1]
    return result


# ── 动量疲劳 (0-30) ─────────────────────────

def _momentum_fatigue(close, volume):
    if len(close) < 30:
        return 15

    price_new_high = close[-1] >= np.max(close[-10:]) * 0.998
    vol_recent = np.mean(volume[-5:])
    vol_prev = np.mean(volume[-10:-5])
    volume_decline = vol_recent < vol_prev * 0.85

    penalty = 0
    if price_new_high and volume_decline:
        penalty += 20

    rsi = _rsi_series(close)
    if len(rsi) >= 5 and not np.isnan(rsi[-1]) and not np.isnan(rsi[-5]):
        if close[-1] > close[-5] and rsi[-1] < rsi[-5] * 0.98:
            penalty += 15

    macd_line = _ema(close, 12) - _ema(close, 26)
    signal = _ema(macd_line, 9)
    hist = macd_line - signal

    if len(hist) >= 4 and hist[-1] > 0:
        if hist[-1] < hist[-2] and hist[-2] < hist[-3]:
            penalty += 10

    return int(max(0, 30 - penalty))


# ── 波动调整 (0-20 + 系数) ──────────────────

def _true_range(high, low, close):
    tr = np.zeros_like(close)
    tr[0] = high[0] - low[0]
    for i in range(1, len(close)):
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
    return tr


def _atr(high, low, close, period=14):
    tr = _true_range(high, low, close)
    atr = np.full_like(close, np.nan)
    atr[:period] = np.mean(tr[:period])
    for i in range(period, len(close)):
        atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period
    return float(atr[-1]) if not np.isnan(atr[-1]) else 0.0


def _volatility_adjust(high, low, close):
    if len(close) < 60:
        return 10, 1.0

    atr14 = _atr(high, low, close, 14)
    atr60 = _atr(high, low, close, 60)
    atr_ratio = atr14 / atr60 if atr60 > 0 else 1.0

    if atr_ratio < 0.8:
        return 20, 1.0
    elif atr_ratio > 1.5:
        return 5, 0.5
    elif atr_ratio > 1.2:
        return 10, 0.75
    else:
        return 15, 1.0


# ── 微观结构 (0-10) ─────────────────────────

def _market_micro(volume):
    if len(volume) < 5 or np.all(volume == 0):
        return 5

    cur = volume[-1]
    ma5 = np.mean(volume[-5:])

    if cur > ma5 * 1.5:
        return 2
    elif cur > ma5 * 1.2:
        return 10
    elif cur < ma5 * 0.7:
        return 3
    else:
        return 8


# ── 资金出逃检测 ────────────────────────────

def _is_capital_flight(close, volume):
    if len(close) < 4:
        return False

    down = 0
    for i in range(-3, 0):
        if close[i] < close[i - 1] and volume[i] > volume[i - 1] * 1.1:
            down += 1
    return down >= 2


# ═══════════════════════════════════════════════
#  K线技术数据
# ═══════════════════════════════════════════════

def _gugu_angles(closes, n):
    """Compatibility wrapper; calculation lives in services.analytics."""
    return gugu_angle_series(closes, n)


def _calc_chart_data(ts, code):
    """获取个股日线 + 计算 MA/RSI/MACD/KDJ/斜率"""
    try:
        ts_code = ts.code_to_tscode(code)
    except Exception:
        ts_code = code

    end = datetime.now()
    start = end - timedelta(days=180)

    df = ts.daily(
        ts_code=ts_code,
        start_date=start.strftime("%Y%m%d"),
        end_date=end.strftime("%Y%m%d"),
    )
    if df is None or df.empty:
        return None

    df = df.sort_values("trade_date").reset_index(drop=True)
    dates = df["trade_date"].tolist()
    op = df["open"].values.astype(float)
    hi = df["high"].values.astype(float)
    lo = df["low"].values.astype(float)
    cl = df["close"].values.astype(float)
    vo = df["vol"].values.astype(float) if "vol" in df.columns else np.zeros_like(cl)

    n = len(cl)

    # MA
    def _ma(data, p):
        if n < p:
            return [None] * n
        result = np.convolve(data, np.ones(p) / p, mode="valid")
        pad = [None] * (n - len(result))
        return pad + [round(float(v), 2) for v in result]

    ma5 = _ma(cl, 5)
    ma10 = _ma(cl, 10)
    ma20 = _ma(cl, 20)
    ma1 = _ma(cl, 1)  # 1日线 = 当日收盘价
    ma60 = _ma(cl, 60)

    # 均量线
    vol_ma5 = _ma(vo, 5)
    vol_ma20 = _ma(vo, 20)

    # RSI
    rsi_raw = _rsi_series(cl)
    rsi = [None if np.isnan(v) else round(float(v), 2) for v in rsi_raw]

    # MACD
    macd_line = _ema(cl, 12) - _ema(cl, 26)
    signal = _ema(macd_line, 9)
    histogram = macd_line - signal

    # KDJ(9,3,3)
    def _rolling_max(data, window):
        m = np.full_like(data, np.nan)
        for i in range(window, len(data)):
            m[i] = np.max(data[i - window:i])
        return m

    def _sma(data, period):
        """平滑移动平均（KDJ用）"""
        result = np.full_like(data, np.nan)
        for i in range(len(data)):
            if i == 0:
                result[i] = data[i]
            elif np.isnan(result[i - 1]):
                result[i] = data[i]
            else:
                result[i] = (result[i - 1] * (period - 1) + data[i]) / period
        return result

    lowest_low = _rolling_min(lo, 9)
    highest_high = _rolling_max(hi, 9)
    rsv = (cl - lowest_low) / (highest_high - lowest_low + 1e-8) * 100
    kdj_k = _sma(rsv, 3)
    kdj_d = _sma(kdj_k, 3)
    kdj_j = 3 * kdj_k - 2 * kdj_d

    # 咕咕嘎嘎斜率角度 A5/A10/A20/A30 (度°, 两日平滑)
    slope = {f"a{p}": _gugu_angles(cl, p) for p in (5, 10, 20, 30)}

    return {
        "dates": dates,
        "open": [round(float(v), 2) for v in op],
        "high": [round(float(v), 2) for v in hi],
        "low": [round(float(v), 2) for v in lo],
        "close": [round(float(v), 2) for v in cl],
        "volume": [int(v) for v in vo],
        "ma5": ma5,
        "ma10": ma10,
        "ma20": ma20,
        "ma1": ma1,
        "ma60": ma60,
        "vol_ma5": vol_ma5,
        "vol_ma20": vol_ma20,
        "rsi": rsi,
        "macd": {
            "line": [round(float(v), 4) for v in macd_line.tolist()],
            "signal": [round(float(v), 4) for v in signal.tolist()],
            "histogram": [round(float(v), 4) for v in histogram.tolist()],
        },
        "kdj": {
            "k": [round(float(v), 2) if not np.isnan(v) else None for v in kdj_k.tolist()],
            "d": [round(float(v), 2) if not np.isnan(v) else None for v in kdj_d.tolist()],
            "j": [round(float(v), 2) if not np.isnan(v) else None for v in kdj_j.tolist()],
        },
        "slope": slope,
        "atr14": round(_atr(hi, lo, cl, 14), 4) if len(cl) > 14 else None,
    }


# ═══════════════════════════════════════════════
#  CANSLIM 详情（直接从缓存读取）
# ═══════════════════════════════════════════════

def _fill_momentum(details, code):
    """缓存没有动量数据时，用 _fetch_chart_single 补上"""
    i_dim = details.get("I", {})
    if i_dim.get("momentum_score") is None or i_dim.get("momentum_score", 0) == 0:
        try:
            from app.legacy.services.canslim import _fetch_chart_single
            chart = _fetch_chart_single(code)[1]
            mom_score = chart.get("momentum_score", 0)
            if mom_score != 0:
                details["I"] = {
                    "pass": bool(0 < mom_score <= 100),
                    "value": f"{mom_score:.4f}",
                    "desc": "25日动量（年化×R²，五福算法）",
                    "threshold": "0<得分≤100",
                    "momentum_annualized": chart.get("momentum_annualized", 0),
                    "momentum_r2": chart.get("momentum_r2", 0),
                    "momentum_score": mom_score,
                }
        except Exception:
            pass

# ── G 维度刷新缓存（模块级，一次计算多次复用） ──
_refresh_g_cache: dict = {}  # {trade_date: set(top_sectors)}


def _refresh_g_dimension(details: dict, industry: str):
    """
    用当前板块排名刷新 CANSLIM 缓存的 G 维度。
    解决 _calc_sector_rankings 在 CANSLIM 扫描时失败导致 G 永远"板块一般"的问题。
    模块级缓存 trade_date→top_sectors，同一天只算一次。
    """
    # G 已经亮灯 → 不需要刷新
    if details.get("G", {}).get("pass"):
        return
    if not industry:
        return

    today_str = _market_today_str()

    # 检查模块级缓存
    if today_str not in _refresh_g_cache:
        # 优先读 sector_pool 缓存文件（避免重复 API 调用）
        sector_cache_file = _SECTOR_POOL_CACHE_DIR / f"sector_pool_{today_str}.json"
        if sector_cache_file.exists():
            try:
                with open(sector_cache_file, "r", encoding="utf-8") as f:
                    pool_data = json.load(f)
                _refresh_g_cache[today_str] = set(pool_data.get("sectors", []))
                logger.info(f"G维度刷新: 从 sector_pool 缓存读取 {len(_refresh_g_cache[today_str])} 个板块")
            except Exception:
                pass

        # sector_pool 缓存也没有 → 实时算
        if today_str not in _refresh_g_cache:
            try:
                sector_data = _calc_sector_rankings(today_str)
                top_sectors = set(sector_data.get("top_sectors", []))
                if top_sectors:
                    _refresh_g_cache[today_str] = top_sectors
                    logger.info(f"G维度刷新: 实时计算得到 {len(top_sectors)} 个板块")
            except Exception as e:
                logger.warning(f"G 维度刷新失败: {e}")
                return

    current_top = _refresh_g_cache.get(today_str, set())
    if not current_top:
        return

    # 检查行业是否在当前 top_sectors 中
    g_pass = industry in current_top
    if g_pass:
        details["G"] = {
            "pass": True,
            "value": "⚡板块走强",
            "desc": "所属行业在5/10/20日板块涨幅前6",
            "industry": industry,
        }


def _get_canslim_detail(code):
    """从 CANSLIM 缓存中查找指定股票（优先全量缓存，没有则实时查）"""
    import json

    # 先查当前 canslim_screen 缓存（最快）
    result = canslim_screen()
    for stock in result.get("stocks_all", result.get("stocks", [])):
        if stock["code"] == code:
            details = dict(stock.get("details", {}))
            _fill_momentum(details, code)
            _refresh_g_dimension(details, stock.get("industry", ""))
            return {
                "score": stock["score"],
                "details": details,
                "industry": stock.get("industry", ""),
                "price": stock.get("price", 0),
                "change_pct": stock.get("change_pct", 0),
            }

    # 不在当日池子里 → 翻最近3天缓存文件（可能之前入选过）
    cache_dir = CACHE_DIR
    for i in range(3):
        d = (datetime.now() - timedelta(days=i)).strftime("%Y%m%d")
        f = cache_dir / f"canslim_{d}.json"
        if f.exists():
            with open(f, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            for s in data.get("stocks_all", data.get("stocks", [])):
                if s["code"] == code:
                    details = dict(s.get("details", {}))
                    _fill_momentum(details, code)
                    _refresh_g_dimension(details, s.get("industry", ""))
                    return {
                        "score": s["score"],
                        "details": details,
                        "industry": s.get("industry", ""),
                        "price": s.get("price", 0),
                        "change_pct": s.get("change_pct", 0),
                    }

    # 缓存里都没有 → 用 lookup 接口实时查
    try:
        from app.legacy.http.canslim import lookup_stock
        lr = lookup_stock(code)
        if lr.get("found") and lr.get("stock"):
            st = lr["stock"]
            details = dict(st.get("details", {}))
            industry = st.get("industry", "")

            # 用缓存的全市场数据补全 L 维的板块排名
            if details.get("L", {}).get("sector_count", 0) == 0 and industry:
                _enrich_L_dimension(details, code, industry)

            _refresh_g_dimension(details, industry)

            return {
                "score": st["score"],
                "details": details,
                "industry": industry,
                "price": st.get("price", 0),
                "change_pct": st.get("change_pct", 0),
            }
    except Exception as e:
        logger.warning(f"CANSLIM lookup 失败 {code}: {e}")

    return {"score": 0, "details": {}, "industry": "", "price": 0, "change_pct": 0}


def _enrich_L_dimension(details, code, industry):
    """从全市场数据补全 L 维度的板块排名（不仅限于缓存）"""
    if not industry:
        return
    try:
        import json
        from datetime import datetime, timedelta
        from app.data_sources.tushare.client import get_client

        my_rps = details.get("RPS", 50)

        # 先翻缓存：找同行业且有RPS的股票
        cache_dir = CACHE_DIR
        peers = []
        for i in range(3):
            d = (datetime.now() - timedelta(days=i)).strftime("%Y%m%d")
            f = cache_dir / f"canslim_{d}.json"
            if not f.exists():
                continue
            with open(f, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            for s in data.get("stocks_all", []):
                if s.get("industry") == industry and s.get("details", {}).get("RPS", 0) > 0:
                    peers.append(s["details"]["RPS"])

        # 缓存不够 → 拉全市场该行业所有股票的RPS，自己算百分位
        if len(peers) < 3:
            ts = get_client()
            df_basic = ts.stock_basic()
            if df_basic is not None and not df_basic.empty:
                industry_codes = df_basic[df_basic["industry"] == industry]["ts_code"].tolist()
                stripped = [c[:6] for c in industry_codes if len(c) >= 6]
                if stripped:
                    from app.legacy.services.canslim import _batch_calc_rps_fast
                    rps_map = _batch_calc_rps_fast(stripped)
                    # rps_map 返回的是原始加权收益，需转百分位
                    vals = np.array(list(rps_map.values()))
                    if len(vals) > 1:
                        ranks = np.argsort(np.argsort(vals))
                        pcts = ranks / max(len(vals) - 1, 1) * 100
                        for (k, _), p in zip(rps_map.items(), pcts):
                            rps_map[k] = round(p, 1)
                    peers = [v for k, v in rps_map.items() if k in stripped]

        if len(peers) < 2:
            return

        peers.sort(reverse=True)
        rank = 1
        for p in peers:
            if my_rps < p:
                rank += 1

        sector_rps = round((1 - rank / len(peers)) * 100, 1)

        l = dict(details.get("L", {}))
        l.update({
            "value": sector_rps,
            "global_rps": round(float(my_rps), 1),
            "sector_rank": rank,
            "sector_count": len(peers),
            "sector_name": industry,
            "pass": sector_rps >= 80,
        })
        details["L"] = l
    except Exception as e:
        logger.warning(f"L维度补全失败 {code}: {e}")


# ═══════════════════════════════════════════════
#  微观结构 + 震仓 + 六维形态识别
# ═══════════════════════════════════════════════

def _calc_micro_analysis(ts, code):
    """计算微观结构 → 震仓检测 → 六维组合评估"""
    try:
        ts_code = ts.code_to_tscode(code)
    except Exception:
        ts_code = code

    end = datetime.now()
    start = end - timedelta(days=180)
    df = ts.daily(ts_code=ts_code, start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
    if df is None or df.empty:
        return None

    df = df.sort_values("trade_date").reset_index(drop=True)
    op = df["open"].values.astype(float)
    hi = df["high"].values.astype(float)
    lo = df["low"].values.astype(float)
    cl = df["close"].values.astype(float)
    vo = df["vol"].values.astype(float) if "vol" in df.columns else np.zeros_like(cl)
    n = len(cl)
    if n < 20:
        return None

    # ── 计算全部微观指标 ──────────────────────
    returns_1d = np.full(n, 0.0)
    returns_1d[1:] = (cl[1:] - cl[:-1]) / (cl[:-1] + 1e-8)
    returns_5d = np.full(n, 0.0)
    if n > 5:
        returns_5d[5:] = (cl[5:] - cl[:-5]) / (cl[:-5] + 1e-8)

    # MA + 斜率
    ma5 = _ma_arr(cl, 5); ma10 = _ma_arr(cl, 10)
    ma20 = _ma_arr(cl, 20); ma60 = _ma_arr(cl, 60)
    ma5_slope = _slope_arr(ma5); ma10_slope = _slope_arr(ma10)
    ma20_slope = _slope_arr(ma20); ma60_slope = _slope_arr(ma60)

    # 收敛度（头部 <60 根处 MA 未成形会整行 NaN；nanmean/nanstd 遇 0~1 个有效值
    # 会抛"空切片/dof≤0"RuntimeWarning 刷屏）。先用 0 占位整行无效的行再求值，
    # 保证 ≥2 个有限值 → 绝不报警，无效行最后统一置 NaN（头部本就是垃圾行）
    ma_stack = np.column_stack([ma5, ma10, ma20, ma60])
    n_valid = np.isfinite(ma_stack).sum(axis=1)
    work = ma_stack.copy()
    work[n_valid < 2] = 0.0
    ma_mean = np.nanmean(work, axis=1)
    ma_std = np.nanstd(work, axis=1)
    ma_mean[n_valid < 2] = np.nan
    ma_std[n_valid < 2] = np.nan
    ma_convergence = ma_std / (np.abs(ma_mean) + 1e-8)

    # 间距比
    diff_5_10 = np.abs(ma5 - ma10)
    diff_10_20 = np.abs(ma10 - ma20)
    ma_spread_ratio = (diff_5_10 / (ma10 + 1e-4)) / (diff_10_20 / (ma20 + 1e-4) + 1e-8)

    # 价格角度
    deviation = (cl - ma20) / (np.abs(ma20) + 1e-8)
    price_ma_angle = np.arctan(deviation * 20) * 180 / np.pi

    # 成交量
    vol_ma5 = _ma_arr(vo, 5)
    vol_ma20 = _ma_arr(vo, 20)
    volume_ratio = vo / (vol_ma5 + 1e-8)
    volume_min_20 = _rolling_min(vo, 20)

    # 量堆叠
    vol_inc = np.zeros(n)
    if n > 2:
        vol_inc[2:] = ((vo[2:] > vo[1:-1]) & (vo[1:-1] > vo[:-2])).astype(float)
    volume_stack_days = _rolling_sum(vol_inc, 5)

    # 脉冲
    vol_ratio_shift = np.roll(volume_ratio, -1); vol_ratio_shift[-1] = 1.5
    volume_pulse = (volume_ratio > 3.0) & (vol_ratio_shift < 1.5)

    # K线实体
    body = np.abs(cl - op)
    hl = hi - lo + 1e-8
    body_ratio = body / hl
    upper_shadow = hi - np.maximum(cl, op)
    lower_shadow = np.minimum(cl, op) - lo
    upper_shadow_ratio = upper_shadow / hl
    lower_shadow_ratio = lower_shadow / hl

    hammer = (lower_shadow_ratio > 0.5) & (body_ratio < 0.3) & (upper_shadow_ratio < 0.1)
    engulfing = np.zeros(n, dtype=bool)
    if n > 1:
        engulfing[1:] = (cl[1:] > op[1:]) & (cl[:-1] < op[:-1]) & (cl[1:] > op[:-1]) & (op[1:] < cl[:-1])

    close_position = (cl - lo) / hl
    low_open_high_close = ((op - lo) / hl < 0.3) & (close_position > 0.6)

    # 底背离
    price_low = np.zeros(n, dtype=bool); vol_not_low = np.zeros(n, dtype=bool)
    for i in range(20, n):
        price_low[i] = cl[i] <= np.min(cl[i-19:i+1])
        vol_not_low[i] = vo[i] > np.min(vo[i-19:i+1]) * 1.2
    divergence_bottom = price_low & vol_not_low

    pv_healthy = np.zeros(n, dtype=bool)
    if n > 1:
        pv_healthy[1:] = (cl[1:] > cl[:-1]) & (vo[1:] > vo[:-1])

    rsi_14 = _rsi_series(cl)
    macd_line = _ema(cl, 12) - _ema(cl, 26)
    macd_signal = _ema(macd_line, 9)
    macd_hist = macd_line - macd_signal

    # 打包为 dict（取最新2行）
    def _lv(arr): return float(arr[-1]) if not np.isnan(arr[-1]) else 0.0
    def _pv(arr): return bool(arr[-1])
    def _iv(arr): return int(arr[-1]) if not np.isnan(arr[-1]) else 0

    L = {k: _lv(v) for k, v in {
        "close": cl, "open": op, "volume": vo,
        "ma5": ma5, "ma10": ma10, "ma20": ma20, "ma60": ma60,
        "ma5_slope": ma5_slope, "ma10_slope": ma10_slope,
        "ma20_slope": ma20_slope, "ma60_slope": ma60_slope,
        "ma_convergence": ma_convergence, "ma_spread_ratio": ma_spread_ratio,
        "price_ma_angle": price_ma_angle,
        "returns_1d": returns_1d, "returns_5d": returns_5d,
        "volume_ratio": volume_ratio, "volume_min_20": volume_min_20,
        "volume_stack_days": volume_stack_days,
        "vol_ma5": vol_ma5, "vol_ma20": vol_ma20,
        "body_ratio": body_ratio, "upper_shadow_ratio": upper_shadow_ratio,
        "lower_shadow_ratio": lower_shadow_ratio,
        "close_position": close_position,
        "rsi_14": rsi_14,
        "macd": macd_hist,
    }.items()}
    B = {k: _pv(v) for k, v in {
        "hammer": hammer, "engulfing": engulfing,
        "divergence_bottom": divergence_bottom,
        "price_volume_healthy": pv_healthy,
        "low_open_high_close": low_open_high_close,
        "volume_pulse": volume_pulse,
    }.items()}
    n_ = n - 1
    P = {
        k: (float(cl[n_-1]) if k == "close"
            else float(ma20_slope[n_-1]) if k == "ma20_slope"
            else float(ma5_slope[n_-1]))
        for k in ["close", "ma20_slope", "ma5_slope"]
    }

    latest = {**L, **B}
    prev = P

    # ── 震仓识别 ──
    shakeout = _detect_shakeout(cl, ma5, ma20, rsi_14, n)

    # ── 六维组合评估 ──
    combo_results = _evaluate_all_combos(latest, prev)

    # ── 咕咕嘎嘎斜率角度 A20（板块股池硬条件：近10日内曾 > 45°） ──
    a20_series = _gugu_angles(cl, 20)
    if a20_series:
        recent = [v for v in a20_series[-10:] if v is not None]
        a20_peak10 = max(recent) if recent else None   # 近10日峰值角度
    else:
        a20_peak10 = None

    return {
        "shakeout": shakeout,
        "combos": combo_results,
        "a20_peak10": a20_peak10,
    }


# ── 数组工具 ─────────────────────────────────

def _ma_arr(data, p):
    """滞后窗口移动平均（金融标准：MA[i]=mean of data[i-p+1:i+1]）"""
    if len(data) < p:
        return np.full_like(data, np.nan)
    valid = np.convolve(data, np.ones(p) / p, mode="valid")
    return np.concatenate([np.full(p - 1, np.nan), valid])


def _slope_arr(data, window=5):
    s = np.full_like(data, np.nan)
    if len(data) > window:
        s[window:] = (data[window:] - data[:-window]) / (np.abs(data[:-window]) + 1e-8)
    return s


def _rolling_min(data, window):
    m = np.full_like(data, np.nan)
    for i in range(window, len(data)):
        m[i] = np.min(data[i-window:i])
    return m


def _rolling_sum(data, window):
    """滞后窗口滚动求和"""
    if len(data) < window:
        return np.zeros_like(data)
    valid = np.convolve(data, np.ones(window, dtype=int), mode="valid")
    return np.concatenate([np.zeros(window - 1), valid])


# ── 震仓识别 ─────────────────────────────────

def _detect_shakeout(cl, ma5, ma20, rsi_14, n):
    if n < 10:
        return {"detected": False, "detail": "数据不足(＜10天)"}

    recent_ma5 = ma5[-6:]
    recent_ma20 = ma20[-6:]
    cross = int(np.sum(np.abs(np.diff((recent_ma5 > recent_ma20).astype(int)))))

    rsi_last = rsi_14[-1]
    rsi_recent = rsi_14[-5:]
    rsi_chaotic = bool(40 < rsi_last < 60) and bool(np.nanstd(rsi_recent) < 5)

    cmin = np.min(cl[-10:])
    cmax = np.max(cl[-10:])
    price_range = float((cmax - cmin) / (cl[-1] + 1e-8) * 100)
    price_sideways = price_range < 4

    detected = bool(cross >= 2 and rsi_chaotic and price_sideways)
    return {
        "detected": detected,
        "cross_count": cross,
        "rsi_chaotic": rsi_chaotic,
        "rsi_latest": round(float(rsi_last), 1) if not np.isnan(rsi_last) else None,
        "price_range_pct": round(price_range, 2),
        "detail": f"均线交叉{cross}次, RSI混沌{rsi_chaotic}, 振幅{price_range:.2f}%",
    }


# ── 六维组合评估 ─────────────────────────────

COMBO_CONFIG = [
    ("combo_3", "突破型放量启动", 1),
    ("combo_4", "主升浪回踩低吸", 2),
    ("combo_2", "洗盘期缩量回调", 3),
    ("combo_1", "吸筹期地量地价", 4),
    ("combo_5", "极端超跌反弹", 5),
    ("combo_6", "标准多头排列", 6),
]


def _score_combo(core_list, edge_list):
    core_met = sum(1 for c in core_list if c["pass"])
    edge_met = sum(1 for e in edge_list if e["pass"])
    core_total = len(core_list)
    edge_total = len(edge_list)
    if core_total == 0:
        return False, 0.0, core_met, edge_met, core_total, edge_total
    core_pass = core_met == core_total
    edge_ratio = edge_met / edge_total if edge_total > 0 else 0.0
    score = (core_met / core_total * 3 + edge_ratio * 1) / 4 * 100
    passed = core_pass and score >= 90
    return passed, round(score, 1), core_met, edge_met, core_total, edge_total


def _evaluate_all_combos(L, P):
    """L=最新日指标, P=前一日部分指标"""
    results = []

    # ── combo_3: 突破放量 ──
    c3_core = [
        {"key": "breakout", "name": "涨幅>4%", "pass": L["returns_1d"] > 0.04, "value": f"{L['returns_1d']*100:.2f}%"},
        {"key": "volume_surge", "name": "量比>1.3", "pass": L["volume_ratio"] > 1.3, "value": f"{L['volume_ratio']:.2f}"},
        {"key": "ma_converge", "name": "均线收敛<0.025", "pass": L["ma_convergence"] < 0.025, "value": f"{L['ma_convergence']:.4f}"},
        {"key": "price_angle", "name": "价格角度>25°", "pass": L["price_ma_angle"] > 25, "value": f"{L['price_ma_angle']:.1f}°"},
    ]
    c3_edge = [
        {"key": "ma_spread", "name": "均线间距比>1.8", "pass": L["ma_spread_ratio"] > 1.8, "value": f"{L['ma_spread_ratio']:.2f}"},
        {"key": "body_strong", "name": "实体占比>50%", "pass": L["body_ratio"] > 0.5, "value": f"{L['body_ratio']:.2f}"},
        {"key": "engulfing", "name": "吞没形态", "pass": L["engulfing"], "value": "是" if L["engulfing"] else "否"},
        {"key": "close_high", "name": "收盘位于上80%", "pass": L["close_position"] > 0.8, "value": f"{L['close_position']:.2f}"},
        {"key": "vol_stack", "name": "量能堆叠≥2天", "pass": L["volume_stack_days"] >= 2, "value": f"{int(L['volume_stack_days'])}天"},
        {"key": "no_pump", "name": "无放量脉冲", "pass": not L["volume_pulse"], "value": "有" if L["volume_pulse"] else "无"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c3_core, c3_edge)
    results.append({"type": "combo_3", "name": "突破型放量启动", "priority": 1,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c3_core, "edge": c3_edge})

    # ── combo_4: 回踩低吸 ──
    dev_ma10 = (L["close"] - L["ma10"]) / L["ma10"] if L["ma10"] != 0 else 0
    c4_core = [
        {"key": "bull_arrange", "name": "多头排列 close>MA5>MA10>MA20", "pass": L["close"] > L["ma5"] > L["ma10"] > L["ma20"], "value": "是" if L["close"] > L["ma5"] > L["ma10"] > L["ma20"] else "否"},
        {"key": "touch_ma10", "name": "回踩MA10±3%", "pass": abs(dev_ma10) < 0.03, "value": f"{dev_ma10*100:.2f}%"},
        {"key": "ma20_up", "name": "MA20向上", "pass": L["ma20_slope"] > 0, "value": f"{L['ma20_slope']*100:.4f}%"},
        {"key": "vol_shrink", "name": "缩量 量比<0.8", "pass": L["volume_ratio"] < 0.8, "value": f"{L['volume_ratio']:.2f}"},
    ]
    c4_edge = [
        {"key": "lower_shadow", "name": "下影线>35%", "pass": L["lower_shadow_ratio"] > 0.35, "value": f"{L['lower_shadow_ratio']:.2f}"},
        {"key": "close_pos", "name": "收盘中上>0.55", "pass": L["close_position"] > 0.55, "value": f"{L['close_position']:.2f}"},
        {"key": "ma_spread", "name": "均线间距比>1.3", "pass": L["ma_spread_ratio"] > 1.3, "value": f"{L['ma_spread_ratio']:.2f}"},
        {"key": "above_ma20", "name": "高于MA2%以上", "pass": (L["close"] / L["ma20"] - 1) > 0.02, "value": f"{(L['close']/L['ma20']-1)*100:.2f}%"},
        {"key": "vol_healthy", "name": "量>MA20均量40%", "pass": L["volume"] > L["vol_ma20"] * 0.4, "value": "是" if L["volume"] > L["vol_ma20"] * 0.4 else "否"},
        {"key": "slope_accel", "name": "MA5斜率>-0.02不加速跌", "pass": L["ma5_slope"] > -0.02, "value": f"{L['ma5_slope']*100:.4f}%"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c4_core, c4_edge)
    results.append({"type": "combo_4", "name": "主升浪回踩低吸", "priority": 2,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c4_core, "edge": c4_edge})

    # ── combo_2: 洗盘回调 ──
    dev_ma10_2 = (L["close"] - L["ma10"]) / L["ma10"] if L["ma10"] != 0 else 0
    c2_core = [
        {"key": "touch_ma10_2", "name": "回踩MA10下方2-5%", "pass": -0.05 < dev_ma10_2 < -0.02, "value": f"{dev_ma10_2*100:.2f}%"},
        {"key": "above_ma20", "name": "仍在MA20之上", "pass": L["close"] > L["ma20"], "value": f"{L['close']:.2f} > {L['ma20']:.2f}"},
        {"key": "rsi_neutral", "name": "RSI 45-60中性区", "pass": 45 < L["rsi_14"] < 60, "value": f"{L['rsi_14']:.1f}"},
    ]
    c2_edge = [
        {"key": "ma_bull", "name": "MA5/10>MA20多头", "pass": L["ma5"] > L["ma20"] and L["ma10"] > L["ma20"], "value": "是" if L["ma5"] > L["ma20"] and L["ma10"] > L["ma20"] else "否"},
        {"key": "volume_shrink", "name": "缩量 量比<0.7", "pass": L["volume_ratio"] < 0.7, "value": f"{L['volume_ratio']:.2f}"},
        {"key": "long_shadow", "name": "长下影线", "pass": L["lower_shadow_ratio"] > L["body_ratio"] * 1.5, "value": f"下{L['lower_shadow_ratio']:.2f} 体{L['body_ratio']:.2f}"},
        {"key": "no_pulse", "name": "无放量脉冲", "pass": not L["volume_pulse"], "value": "有" if L["volume_pulse"] else "无"},
        {"key": "close_pos", "name": "收盘中位>0.5", "pass": L["close_position"] > 0.5, "value": f"{L['close_position']:.2f}"},
        {"key": "slope_diff", "name": "MA5斜率>MA10斜率", "pass": L["ma5_slope"] > L["ma10_slope"], "value": f"MA5:{L['ma5_slope']*100:.3f}% MA10:{L['ma10_slope']*100:.3f}%"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c2_core, c2_edge)
    results.append({"type": "combo_2", "name": "洗盘期缩量回调", "priority": 3,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c2_core, "edge": c2_edge})

    # ── combo_1: 吸筹地量 ──
    c1_core = [
        {"key": "ma20_shake", "name": "价格距MA20±3%", "pass": abs(L["close"] - L["ma20"]) / L["ma20"] < 0.03, "value": f"{abs(L['close']-L['ma20'])/L['ma20']*100:.2f}%"},
        {"key": "rsi_low", "name": "RSI<40", "pass": L["rsi_14"] < 40, "value": f"{L['rsi_14']:.1f}"},
        {"key": "volume_dry", "name": "地量", "pass": (L["volume"] < L["vol_ma20"] * 0.6) or (abs(L["volume"] - L["volume_min_20"]) < 0.01), "value": f"量{L['volume']/1e4:.0f}万 MA20均{L['vol_ma20']/1e4:.0f}万"},
    ]
    c1_edge = [
        {"key": "slope_up", "name": "MA20斜率回升", "pass": L["ma20_slope"] > P["ma20_slope"], "value": f"{L['ma20_slope']*100:.4f}% > {P['ma20_slope']*100:.4f}%"},
        {"key": "convergence", "name": "均线收敛<0.03", "pass": L["ma_convergence"] < 0.03, "value": f"{L['ma_convergence']:.4f}"},
        {"key": "hammer", "name": "锤子线", "pass": L["hammer"], "value": "是" if L["hammer"] else "否"},
        {"key": "divergence", "name": "底部背离", "pass": L["divergence_bottom"], "value": "是" if L["divergence_bottom"] else "否"},
        {"key": "close_pos", "name": "收盘偏上>0.6", "pass": L["close_position"] > 0.6, "value": f"{L['close_position']:.2f}"},
        {"key": "pv_healthy", "name": "价量健康", "pass": L["price_volume_healthy"], "value": "是" if L["price_volume_healthy"] else "否"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c1_core, c1_edge)
    results.append({"type": "combo_1", "name": "吸筹期地量地价", "priority": 4,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c1_core, "edge": c1_edge})

    # ── combo_5: 超跌反弹 ──
    c5_core = [
        {"key": "deep_fall", "name": "5日跌>6%或RSI<28", "pass": (L["returns_5d"] < -0.06) or (L["rsi_14"] < 28), "value": f"5日{L['returns_5d']*100:.2f}% RSI{L['rsi_14']:.1f}"},
        {"key": "volume_freeze", "name": "缩量冻结", "pass": (abs(L["volume"] - L["volume_min_20"]) < 0.01) or (L["volume"] < L["vol_ma20"] * 0.5), "value": f"量{L['volume']/1e4:.0f}万 MA20均{L['vol_ma20']/1e4:.0f}万"},
        {"key": "far_ma60", "name": "低于MA60>6%", "pass": (L["close"] - L["ma60"]) / L["ma60"] < -0.06, "value": f"{(L['close']-L['ma60'])/L['ma60']*100:.2f}%"},
    ]
    c5_edge = [
        {"key": "ma_converge", "name": "均线收敛<0.04", "pass": L["ma_convergence"] < 0.04, "value": f"{L['ma_convergence']:.4f}"},
        {"key": "rebound", "name": "首次反弹翻红", "pass": L["returns_1d"] > 0, "value": f"{L['returns_1d']*100:.2f}%"},
        {"key": "hammer_engulf", "name": "锤子线/吞没反转", "pass": L["hammer"] or (L["engulfing"] and L["returns_1d"] > 0.03), "value": "是" if L["hammer"] or (L["engulfing"] and L["returns_1d"] > 0.03) else "否"},
        {"key": "divergence", "name": "底部背离", "pass": L["divergence_bottom"], "value": "是" if L["divergence_bottom"] else "否"},
        {"key": "low_open_high", "name": "低开高走", "pass": L["low_open_high_close"], "value": "是" if L["low_open_high_close"] else "否"},
        {"key": "slope_recover", "name": "MA20斜率回升", "pass": L["ma20_slope"] > P["ma20_slope"], "value": f"{L['ma20_slope']*100:.4f}% > {P['ma20_slope']*100:.4f}%"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c5_core, c5_edge)
    results.append({"type": "combo_5", "name": "极端超跌反弹", "priority": 5,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c5_core, "edge": c5_edge})

    # ── combo_6: 标准多头排列 ──
    c6_core = [
        {"key": "ma_bull", "name": "MA5>MA10>MA20多头", "pass": L["ma5"] > L["ma10"] > L["ma20"], "value": "是" if L["ma5"] > L["ma10"] > L["ma20"] else "否"},
        {"key": "price_above_ma5", "name": "close>MA5", "pass": L["close"] > L["ma5"], "value": f"{L['close']:.2f} > {L['ma5']:.2f}"},
        {"key": "ma20_up", "name": "MA20向上", "pass": L["ma20_slope"] > 0, "value": f"{L['ma20_slope']*100:.4f}%"},
        {"key": "volume_healthy", "name": "量比>1.0", "pass": L["volume_ratio"] > 1.0, "value": f"{L['volume_ratio']:.2f}"},
    ]
    c6_edge = [
        {"key": "close_pos", "name": "收盘偏上>0.5", "pass": L["close_position"] > 0.5, "value": f"{L['close_position']:.2f}"},
        {"key": "body_strong", "name": "实体占比>40%", "pass": L["body_ratio"] > 0.4, "value": f"{L['body_ratio']:.2f}"},
        {"key": "no_long_shadow", "name": "上影线<30%", "pass": L["upper_shadow_ratio"] < 0.3, "value": f"{L['upper_shadow_ratio']:.2f}"},
        {"key": "macd_positive", "name": "MACD>0", "pass": L["macd"] > 0, "value": f"{L['macd']:.4f}"},
        {"key": "vol_ma_up", "name": "均量线多头", "pass": L["vol_ma5"] > L["vol_ma20"], "value": f"MA5:{L['vol_ma5']/1e4:.0f} MA20:{L['vol_ma20']/1e4:.0f}"},
        {"key": "rsi_healthy", "name": "RSI 40-70健康区", "pass": 40 < L["rsi_14"] < 70, "value": f"{L['rsi_14']:.1f}"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c6_core, c6_edge)
    results.append({"type": "combo_6", "name": "标准多头排列", "priority": 6,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c6_core, "edge": c6_edge})

    # 按优先级排序，最佳组合（最高优先级且通过）
    results.sort(key=lambda x: x["priority"])
    best = None
    for r in results:
        if r["passed"]:
            best = {"type": r["type"], "name": r["name"], "score": r["score"]}
            break

    return {"results": results, "best": best}


# ═══════════════════════════════════════════════
#  Endpoint 3: 板块轮动股池
# ═══════════════════════════════════════════════

_SECTOR_POOL_CACHE_DIR = CACHE_DIR

# 板块轮动股池筛选逻辑版本：改筛选条件(市值/换手/斜率/删除等)时 +1，
# 旧缓存自动作废重算，不用手动删缓存文件
_POOL_LOGIC_VERSION = 5  # v5: 剔除北交所(92新码/.BJ后缀) + v4: 个股分析与池子同轮算完才落盘


@router.get("/sector-pool")
def get_sector_pool(date: str = None, force: bool = False):
    """
    板块轮动股池：基于 5/10/20 日涨幅前6板块的个股筛选。

    筛选步骤:
      1. 取 5/10/20 日涨幅前6板块，合并去重
      2. 取这些板块的所有个股
      3. 剔除: 创业板/科创板/ST/北交所/次新股(上市<1年)
      4. 剔除: 流通市值<10亿 或 >3000亿，换手率<2%
      5. 逐只: 近10日内 A20 斜率峰值 ≤45° 出局 → 并行计算 6 维组合形态
      6. 返回通过组合的个股列表 + 通过数/总数

    缓存按日期（一天只算一次），复用 CANSLIM 已有的板块排名和行情数据。
    当天无缓存 / 强制刷新时，计算放后台线程，立即返回 {"status":"computing"}，
    前端轮询本端点直到拿到完整结果；池子算完还会自动预热池内个股分析缓存。
    """
    today_str = _market_today_str()
    target_date = date or today_str
    cache_file = _SECTOR_POOL_CACHE_DIR / f"sector_pool_{target_date}.json"

    # ── 读缓存（非强制刷新，且筛选逻辑版本一致才命中） ──
    if cache_file.exists() and not force:
        with open(cache_file, "r", encoding="utf-8") as f:
            cached = json.load(f)
        if cached.get("logic_version") == _POOL_LOGIC_VERSION:
            logger.info(f"板块轮动股池缓存命中（{target_date}），{cached.get('combo_passed', 0)}/{cached.get('total', 0)} 通过")
            return cached
        logger.info(f"筛选逻辑版本过期 v{cached.get('logic_version')} → v{_POOL_LOGIC_VERSION}，重算")
    elif force:
        # 强制重算：先删旧缓存文件 → 完成前所有请求只见 "未就绪"（触发后台计算或轮询），
        # 不会误读到旧股池；后台线程意外死亡时，下次普通刷新也能自动重新发起计算
        try:
            cache_file.unlink(missing_ok=True)
            logger.info(f"板块轮动股池强制重算（{target_date}）：已清除旧缓存")
        except Exception as e:
            logger.warning(f"清除板块轮动旧缓存失败: {e}")

    # ── 无缓存/强制刷新：后台线程计算（同日期在跑则不重复启动） ──
    _spawn_bg(f"pool:{target_date}", _compute_sector_pool, target_date)
    return {
        "status": "computing",
        "date": target_date,
        "message": "板块轮动股池后台计算中（首次约 1~3 分钟），算完自动刷新，本页可继续浏览其他内容",
    }


def _write_empty_pool(cache_file: Path, target_date: str, sectors: list | None = None) -> dict:
    """空结果也落盘（带 logic_version），避免源数据为空时前端无限轮询触发重算"""
    result = {
        "stocks": [], "total": 0, "combo_passed": 0, "total_candidates": 0,
        "sectors": list(sectors or []), "date": target_date,
        "logic_version": _POOL_LOGIC_VERSION, "empty": True,
    }
    try:
        _SECTOR_POOL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, default=str)
    except Exception as e:
        logger.warning(f"空股池结果缓存写入失败: {e}")
    return result


def _compute_sector_pool(target_date: str) -> dict:
    """(后台线程) 完整计算板块轮动股池：写当天缓存，随后预热池内个股分析缓存"""
    cache_file = _SECTOR_POOL_CACHE_DIR / f"sector_pool_{target_date}.json"

    # ── 1) 获取板块涨幅排名 ──
    sector_data = _calc_sector_rankings(target_date)
    rankings = sector_data.get("rankings", {})
    top_sectors: set = set()
    for period in ["5日", "10日", "20日"]:
        for ind_name, _ in rankings.get(period, []):
            top_sectors.add(ind_name)

    if not top_sectors:
        logger.warning("板块排名数据为空")
        return _write_empty_pool(cache_file, target_date)

    logger.info(f"板块轮动: {len(top_sectors)} 个板块: {sorted(top_sectors)[:10]}{'...' if len(top_sectors) > 10 else ''}")
    ts = get_client()

    # ── 2) 获取个股行业归属 ──
    df_stock = ts.stock_basic()
    if df_stock is None or df_stock.empty:
        return _write_empty_pool(cache_file, target_date)

    in_sector = df_stock[df_stock["industry"].isin(top_sectors)].copy()
    if in_sector.empty:
        return _write_empty_pool(cache_file, target_date, list(top_sectors))

    # ── 3) 获取全市场 daily_basic（流通市值/换手率） ──
    df_basic = ts.daily_basic(trade_date=target_date)
    if df_basic is None or df_basic.empty:
        prev = _get_prev_trade_date(target_date)
        if prev:
            df_basic = ts.daily_basic(trade_date=prev)

    # ── 4) 合并 + 过滤 ──
    merged = in_sector.merge(
        df_basic[["ts_code", "circ_mv", "turnover_rate"]],
        on="ts_code", how="inner"
    )
    total_raw = len(merged)
    if total_raw == 0:
        return _write_empty_pool(cache_file, target_date, list(top_sectors))

    # 4a) 板板过滤: 创业板(30)/科创板(68)/北交所(8开头老码 + 92开头新码 + .BJ后缀兜底)/ST
    m1 = ~merged["name"].str.contains("ST|退", na=False)
    m2 = ~merged["ts_code"].str.startswith(("68", "30", "8", "92")) & ~merged["ts_code"].str.endswith(".BJ")
    # 4b) 次新股（上市<1年）
    one_yr_ago = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")
    m3 = merged["list_date"] <= one_yr_ago
    # 4c) 流通市值 10亿~3000亿（circ_mv 单位:万元）
    m4 = (merged["circ_mv"] >= 100_000) & (merged["circ_mv"] <= 30_000_000)
    # 4d) 换手率 ≥ 2%
    m5 = merged["turnover_rate"] >= 2.0

    filtered = merged[m1 & m2 & m3 & m4 & m5].copy()
    logger.info(f"板块轮动过滤: {total_raw} → {len(filtered)} 只 "
                f"(ST/板板: {m1.sum()}/{m2.sum()}, 次新: {m3.sum()}, "
                f"市值: {m4.sum()}, 换手: {m5.sum()})")

    # ── 5) 对过滤后的股票并行计算组合形态 ──
    codes = filtered["symbol"].tolist()
    total = len(codes)

    # 个股分析缓存按日历日命名（与 /analysis 端点一致）
    cal_today = datetime.now().strftime("%Y%m%d")

    def _run_combo(code: str) -> dict | None:
        """为单只股票跑 _calc_micro_analysis，提取组合结果；
        过关股票就地同步算完整个股分析并写缓存（吃同一轮并行 + 内存行情缓存），
        保证股池落盘时池内每只股票的分析都已就绪 → 前端切换秒开不现算。"""
        try:
            result = _calc_micro_analysis(ts, code)
            if result is None or not result.get("combos"):
                return None
            # 硬条件: 近10日内 A20 峰值 ≤ 45° 直接出局（曾陡峭拉升过的才保留）
            a20_peak = result.get("a20_peak10")
            if a20_peak is None or a20_peak <= 45:
                return None
            combos = result["combos"]
            any_pass = any(c.get("passed") for c in combos.get("results", []))
            best = combos.get("best")
            row = filtered[filtered["symbol"] == code]
            if row.empty:
                return None
            # ── 过关即预热完整分析（chart/仓位走内存缓存，只多 1 次日线请求） ──
            try:
                _build_analysis(code, cal_today)
            except Exception as e:
                logger.warning(f"个股分析预热失败 {code}: {e}")
            row = row.iloc[0]
            return {
                "code": code,
                "name": row["name"],
                "industry": row.get("industry", ""),
                "combo_passed": any_pass,
                "best_combo": best.get("name") if best else None,
                "best_score": best.get("score", 0) if best else 0,
                "circ_mv": round(float(row["circ_mv"]) / 1e4, 1),  # → 亿元
                "turnover_rate": round(float(row["turnover_rate"]), 2),
            }
        except Exception as e:
            logger.warning(f"组合分析失败 {code}: {e}")
            return None

    passed_list: list = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(_run_combo, c): c for c in codes}
        for f in as_completed(futures):
            r = f.result()
            if r:
                passed_list.append(r)

    passed_count = sum(1 for s in passed_list if s["combo_passed"])
    passed_list.sort(key=lambda x: x["best_score"], reverse=True)

    # total = 通过全部硬过滤（含 20日斜率>45°）实际展示数，与 stocks 列表一致
    result = {
        "stocks": passed_list,
        "total": len(passed_list),
        "total_candidates": total,
        "combo_passed": passed_count,
        "filter_stats": {
            "强势板块内": total_raw,
            "市值10亿~3000亿+换手≥2%": total,
            "近10日A20峰值>45°": len(passed_list),
            "六维组合命中": passed_count,
        },
        "sectors": sorted(top_sectors),
        "date": target_date,
        "logic_version": _POOL_LOGIC_VERSION,
    }

    # ── 6) 写入缓存（此刻池内全部个股分析已在 _run_combo 中同步预热完毕：
    #        文件一落盘，前端展示的每只池内股票点选即是缓存命中秒开） ──
    _SECTOR_POOL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, default=str)
    logger.info(f"板块轮动股池计算完成: {passed_count}/{total} 通过组合 + 个股分析已全部预热，已缓存")

    return result


def _get_prev_trade_date(trade_date: str) -> str | None:
    """获取 trade_date 的前一个交易日（用于盘前/数据缺失时回退）"""
    try:
        from app.data_sources.tushare.client import get_client as _ts
        tc = _ts()
        start = (datetime.strptime(trade_date, "%Y%m%d") - timedelta(days=10)).strftime("%Y%m%d")
        cal = tc.trade_cal(start_date=start, end_date=trade_date)
        if cal is not None and not cal.empty:
            trading = cal[cal["is_open"] == 1].sort_values("cal_date", ascending=False)
            if len(trading) > 1:
                return trading.iloc[1]["cal_date"]
    except Exception:
        pass
    return None
