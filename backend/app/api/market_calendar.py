"""
大盘日历 API — 交割日 / 月末季末 / 节假日 / 财报截止

GET /api/market-calendar?month=YYYYMM&force=0
  month 默认当月；force=1 强制重拉当年交易日历（缓存按年存）

标注规则：
  - 期指交割   ：每月第三个周五，遇休市顺延至下一交易日（中金所）
  - ETF期权到期：每月第四个周三，遇休市顺延至下一交易日（上交所）
  - 月末/季末   ：每月最后一个日历日；3/6/9/12 月末加标季末
  - 财报截止   ：4/30（年报+一季报）、8/31（中报）、10/31（三季报），
                 遇非交易日顺延至下一交易日
  - 节假日     ：chinese_calendar 法定节假日名（调休周末开盘也标注）
"""

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter

from app.tushare_client import get_client

try:
    import pandas as pd
except Exception:
    pd = None

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["market-calendar"])

CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "cache"

# chinese_calendar 可选依赖：装不上时只降级为交易日历，不阻塞功能
try:
    from chinese_calendar import get_holiday_detail
except Exception:
    get_holiday_detail = None

HOLIDAY_CN = {
    "New Year's Day": "元旦",
    "Spring Festival": "春节",
    "Qingming Festival": "清明节",
    "Tomb-sweeping Day": "清明节",
    "Labor Day": "劳动节",
    "Labour Day": "劳动节",
    "Dragon Boat Festival": "端午节",
    "Mid-Autumn Festival": "中秋节",
    "Mid-autumn Festival": "中秋节",
    "National Day": "国庆节",
    "Teachers' Day": "教师节",
    "Army Day": "建军节",
    "International Women's Day": "妇女节",
    "International Children's Day": "儿童节",
}


def _holiday_name(d: date):
    """返回 (是否节假日, 中文名)；包不覆盖的年份返回 (None, None)"""
    if get_holiday_detail is None:
        return None, None
    try:
        is_holiday, en = get_holiday_detail(d)
        return is_holiday, HOLIDAY_CN.get(en, en)
    except Exception:
        return None, None


def _nth_weekday(year: int, month: int, weekday: int, nth: int) -> date:
    """每月第 nth 个 weekday（周一=0）"""
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (nth - 1) * 7)


def _next_trade_day(d: date, trade_days: set) -> date:
    """若 d 非交易日，顺延至其后第一个交易日"""
    cur = d
    while cur not in trade_days:
        cur += timedelta(days=1)
    return cur


def _a50_settle_day(year: int, month: int, trade_days: set):
    """SGX 富时 A50 结算日：合约月倒数第二个交易日（现金结算，隔夜盘影响 A 股开盘）"""
    mdays = sorted(d for d in trade_days if d.year == year and d.month == month)
    if len(mdays) < 2:
        return None
    return mdays[-2]


def _build_year_calendar(year: int, force: bool = False) -> dict:
    """构建某年全年日历标注（文件缓存一年）"""
    cache_file = CACHE_DIR / f"market_cal_{year}.json"
    if cache_file.exists() and not force:
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    ts = get_client()
    df = ts.trade_cal(
        start_date=f"{year}0101",
        end_date=f"{year}1231",
    )
    if df is None or df.empty:
        # 兜底：直接手工按周末休市生成
        raise RuntimeError("trade_cal 拉取失败")

    df = df.sort_values("cal_date").reset_index(drop=True)
    # is_open 可能是字符串 "1"/"0"，统一转 int
    open_flags = df["is_open"].astype(str).str.strip()
    trade_days = set(
        date(int(s[:4]), int(s[4:6]), int(s[6:]))
        for s, f in zip(df["cal_date"].tolist(), open_flags.tolist())
        if f == "1"
    )

    # 各月交割日 / 财报截止日
    month_markers: dict[str, list] = {}
    for m in range(1, 13):
        marks = []
        # 期指交割：第三个周五
        fut = _next_trade_day(_nth_weekday(year, m, 4, 3), trade_days)
        marks.append((fut.isoformat(), "futures"))
        # ETF 期权到期：第四个周三
        opt = _next_trade_day(_nth_weekday(year, m, 2, 4), trade_days)
        marks.append((opt.isoformat(), "etf_option"))
        # SGX A50 结算：倒数第二个交易日
        a50 = _a50_settle_day(year, m, trade_days)
        if a50:
            marks.append((a50.isoformat(), "a50"))
        # 财报截止
        if m in (4, 8, 10):
            rep = _next_trade_day(date(year, m, 30), trade_days)
            marks.append((rep.isoformat(), "report"))
        month_markers[m] = marks

    days = []
    d = date(year, 1, 1)
    while d.year == year:
        iso = d.isoformat()
        is_open = d in trade_days
        is_holiday, hname = _holiday_name(d)
        month_last = (d + timedelta(days=1)).month != d.month
        marks = {m for ds in month_markers[d.month] if ds[0] == iso for m in [ds[1]]}

        entry = {
            "date": iso,
            "is_trade": is_open,
            "holiday": hname if is_holiday else None,
            # 周末开盘 = 调休上班日
            "adjust": is_open and d.weekday() >= 5,
            "futures": "futures" in marks,
            "etf_option": "etf_option" in marks,
            "a50": "a50" in marks,
            "month_end": month_last,
            "quarter_end": month_last and d.month in (3, 6, 9, 12),
            "report": "report" in marks,
        }
        days.append(entry)
        d += timedelta(days=1)

    result = {"year": year, "days": days}
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
    except Exception as e:
        logger.warning(f"market calendar cache write failed: {e}")
    return result


@router.get("/market-calendar")
def market_calendar(month: str = "", force: bool = False):
    """某月大盘日历标注：默认当月"""
    if month and len(month) == 6 and month.isdigit():
        year, mon = int(month[:4]), int(month[4:])
    else:
        now = datetime.now()
        year, mon = now.year, now.month

    try:
        cal = _build_year_calendar(year, force)
    except Exception as e:
        return {"error": f"交易日历拉取失败: {e}"}

    days = [d for d in cal["days"] if d["date"].startswith(f"{year:04d}-{mon:02d}")]
    return {
        "year": year,
        "month": mon,
        "today": datetime.now().strftime("%Y-%m-%d"),
        "days": days,
    }


# ═══════════════════════════════════════════════
#  星期效应统计：指数按周一~周五的平均涨跌 / 胜率
# ═══════════════════════════════════════════════

@router.get("/market-calendar/weekly-effect")
def weekly_effect(years: int = 5, months: int = 0, index: str = "000001.SH", force: bool = False):
    """
    星期效应：上证指数按星期几的平均涨跌幅与胜率
    months > 0 时按近 N 个月统计（1/3/6 月窗口）；
    否则按近 years 年（默认 5 年，覆盖一轮完整牛熊，样本约 240/天）
    """
    end = datetime.now()
    if months > 0:
        months = max(1, min(12, months))
        span = timedelta(days=months * 30 + 15)
        cache_file = CACHE_DIR / f"weekly_effect_{months}m.json"
    else:
        years = max(1, min(10, years))
        span = timedelta(days=365 * years + 30)
        cache_file = CACHE_DIR / f"weekly_effect_{years}y.json"
    start = end - span

    if cache_file.exists() and not force:
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    ts = get_client()
    df = ts.index_daily(
        ts_code=index,
        start_date=start.strftime("%Y%m%d"),
        end_date=end.strftime("%Y%m%d"),
    )
    if df is None or df.empty or pd is None:
        return {"error": "指数日线拉取失败"}

    df = df.sort_values("trade_date").reset_index(drop=True)
    pct = df["pct_chg"].astype(float)
    wd = [datetime.strptime(s, "%Y%m%d").weekday() for s in df["trade_date"]]
    names = ["周一", "周二", "周三", "周四", "周五"]

    stats = []
    for w in range(5):
        sub = pct[[i == w for i in wd]]
        if sub.empty:
            stats.append({"weekday": w, "name": names[w], "avg_pct": 0.0, "win_rate": 0.0, "count": 0})
            continue
        stats.append({
            "weekday": w,
            "name": names[w],
            "avg_pct": round(float(sub.mean()), 2),
            "win_rate": round(float((sub > 0).mean() * 100), 1),
            "count": int(len(sub)),
        })

    result = {
        "index": index,
        "index_name": "上证指数",
        "years": years if months == 0 else 0,
        "months": months,
        "end_date": df["trade_date"].tolist()[-1],
        "stats": stats,
    }
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
    except Exception as e:
        logger.warning(f"weekly effect cache write failed: {e}")
    return result


# ═══════════════════════════════════════════════
#  日内效应：上午 vs 下午强弱（同花顺5分线）+ 日内形态（同花顺日线）
#  数据源：同花顺 d.10jqka.com.cn（a-stock skill 直连，非 tushare/akshare）
# ═══════════════════════════════════════════════

from app.services.ths_kline import ths_client, PERIOD_M5, PERIOD_DAILY


def _is_intraday_complete(rows, day):
    """判断某天5分线是否走完（要求有尾盘 14:55~15:00 的时间戳）。"""
    times = [r["dt"][8:] for r in rows if r["dt"][:8] == day]
    # 5分线尾盘最后一根为 1500（收盘）；盘中仅到 0935~0940 视为未完成
    return any(t >= "1455" for t in times)


def _split_sessions(rows):
    """把某一天的5分K线切分为 上午 / 下午 两个会话。

    上午段：09:35 ~ 11:30；下午段：13:05 ~ 15:00。
    返回各段的 (首开, 末收)，用于计算段内涨跌幅。
    """
    morning = []
    afternoon = []
    for r in rows:
        t = r["dt"]
        hm = t[8:12]
        if "0935" <= hm <= "1130":
            morning.append(r)
        elif "1305" <= hm <= "1500":
            afternoon.append(r)
    def seg(ds):
        if not ds:
            return None
        return {"open": ds[0]["open"], "close": ds[-1]["close"],
                "high": max(x["high"] for x in ds if x["high"] is not None),
                "low": min(x["low"] for x in ds if x["low"] is not None),
                "vol": sum(x["vol"] for x in ds if x["vol"] is not None)}
    return seg(morning), seg(afternoon)


def _classify_shape(prev_close, o, h, l, c, vol):
    """日内形态分类（基于日线开收高低 + 方向）。

    以「开 vs 昨收」和「收 vs 开」定义走高走低；上影/下影刻画冲高回落/探底回升。
    """
    if prev_close is None or prev_close <= 0:
        return "数据不足"
    up = c > o
    gap_up = o > prev_close
    gap_dn = o < prev_close
    upper_wick = h - max(o, c)   # 上影：盘中最高离收盘/开盘的余量
    lower_wick = min(o, c) - l   # 下影：盘中最低离收盘/开盘的余量
    body = abs(c - o)
    rng = max(h - l, 1e-9)

    # ① 高开低走：高开 + 收阴（收 < 开且收 < 昨收）
    if gap_up and not up and c < prev_close:
        return "高开低走"
    # ② 低开高走：低开 + 收阳
    if gap_dn and up and c > prev_close:
        return "低开高走"
    # ③ 高开高走：高开 + 收阳
    if gap_up and up:
        return "高开高走"
    # ④ 低开低走：低开 + 收阴
    if gap_dn and not up and c < prev_close:
        return "低开低走"
    # ⑤ 冲高回落：收阴（或收平近开），上影显著（盘中冲高被砸下）
    if not up and upper_wick > 0.35 * rng:
        return "冲高回落"
    # ⑥ 探底回升：收阳，下影显著（盘中探底被拉起）
    if up and lower_wick > 0.35 * rng:
        return "探底回升"
    # ⑦ 其余：震荡/平盘
    if up:
        return "震荡收涨"
    return "震荡收跌"


@router.get("/market-calendar/intraday-effect")
def intraday_effect(index: str = "000001.SH", force: bool = False):
    """上证指数日内效应：上午 vs 下午强弱 + 日内形态分布。

    数据源：同花顺（a-stock skill 直连）。
      - 5分K线（/30 端点）：同花顺固定只回尾部140段 ≈ 最近3~4个交易日，
        用它把每天精确切分为上午(09:35-11:30) / 下午(13:05-15:00)，算段内涨跌幅。
      - 日线（/01 端点）：尾部近8个月，用它算日内形态（高开低走/低开高走等）占比。
    """
    try:
        m5 = ths_client.fetch(index, PERIOD_M5, force)
        daily = ths_client.fetch(index, PERIOD_DAILY, force)
    except Exception as e:
        return {"error": f"同花顺日内数据拉取失败: {e}"}

    if not m5 or not daily:
        return {"error": "同花顺未能返回分钟/日线数据（数据量为空）"}

    # ── 按天归类5分线，只取「已走完」的完整交易日 ──
    day_map = {}
    for r in m5:
        day_map.setdefault(r["dt"][:8], []).append(r)
    complete_days = [d for d in day_map if _is_intraday_complete(m5, d)]
    complete_days.sort()

    sessions = []
    for d in complete_days:
        am, pm = _split_sessions(day_map[d])
        if am is None or pm is None:
            continue
        sessions.append({
            "date": f"{d[:4]}-{d[4:6]}-{d[6:8]}",
            "am_pct": round((am["close"] / am["open"] - 1) * 100, 2) if am["open"] else None,
            "pm_pct": round((pm["close"] / pm["open"] - 1) * 100, 2) if pm["open"] else None,
            "am_vol_share": round(am["vol"] / (am["vol"] + pm["vol"]) * 100, 1) if (am["vol"] + pm["vol"]) else None,
            "am_high": am["high"], "am_low": am["low"],
            "pm_high": pm["high"], "pm_low": pm["low"],
        })

    # ── 上午 / 下午 聚合统计 ──
    am_vals = [s["am_pct"] for s in sessions if s["am_pct"] is not None]
    pm_vals = [s["pm_pct"] for s in sessions if s["pm_pct"] is not None]
    def agg(vals):
        if not vals:
            return {"avg": None, "win_rate": None, "count": 0}
        return {
            "avg": round(sum(vals) / len(vals), 2),
            "win_rate": round(sum(1 for v in vals if v > 0) / len(vals) * 100, 1),
            "count": len(vals),
        }
    am_agg = agg(am_vals)
    pm_agg = agg(pm_vals)

    # ── 日内形态分布（日线近8个月，相对昨收） ──
    daily_sorted = sorted(daily, key=lambda r: r["dt"])
    shapes = {}
    shape_total = 0
    for i, r in enumerate(daily_sorted):
        if i == 0:
            continue
        prev_close = daily_sorted[i - 1]["close"]
        if prev_close is None or prev_close <= 0:
            continue
        cls = _classify_shape(prev_close, r["open"], r["high"], r["low"], r["close"], r["vol"])
        if cls == "数据不足":
            continue
        day_pct = (r["close"] / prev_close - 1) * 100
        s = shapes.setdefault(cls, {"count": 0, "avg_pct": 0.0})
        s["count"] += 1
        s["avg_pct"] += day_pct
        shape_total += 1
    for k in shapes:
        shapes[k]["avg_pct"] = round(shapes[k]["avg_pct"] / shapes[k]["count"], 2)
    shape_rank = sorted(shapes.items(), key=lambda kv: -kv[1]["count"])

    # ── 综合结论：日内偏好（上午/下午谁强） ──
    bias = None
    if am_agg["avg"] is not None and pm_agg["avg"] is not None:
        if am_agg["avg"] > pm_agg["avg"] + 0.1:
            bias = f"上午相对偏强（上午均{am_agg['avg']:+.1f}% > 下午{pm_agg['avg']:+.1f}%）"
        elif pm_agg["avg"] > am_agg["avg"] + 0.1:
            bias = f"下午相对偏强（下午均{pm_agg['avg']:+.1f}% > 上午{am_agg['avg']:+.1f}%）"
        else:
            bias = "上午/下午强弱相当"

    return {
        "index": index,
        "index_name": "上证指数",
        "source": "同花顺",
        "end_date": daily_sorted[-1]["dt"] if daily_sorted else None,
        "sessions": sessions,
        "am_pct": am_agg,
        "pm_pct": pm_agg,
        "bias": bias,
        "shapes": [{"name": k, "count": v["count"], "avg_pct": v["avg_pct"]} for k, v in shape_rank],
        "shape_total": shape_total,
        "note": "5分K线同花顺仅返回近几个交易日；上午=09:35-11:30，下午=13:05-15:00。日内形态用近8个月日线统计。",
    }
