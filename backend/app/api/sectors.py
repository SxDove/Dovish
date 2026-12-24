"""
板块 ETF 总览 API — 大宗商品/海外/港股/行业主题 ETF

GET /api/sectors/overview → 66 只 ETF K线 + MA1/5/10/20 + 咕咕嘎嘎斜率
   - 数据源：tushare fund_daily（ETF 日线），自动前复权处理份额折算脏点
   - 缓存：按天文件缓存（backend/data/cache/etf_sectors_YYYYMMDD.json）
   - 排序：前端按当日收盘价升/降序切换
"""

import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from fastapi import APIRouter

from app.tushare_client import get_client

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/sectors", tags=["sectors"])

CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "cache"
CACHE_PREFIX = "etf_sectors_"

# ═══════════════════════════════════════════════
#  板块 ETF 池（2026-08 定稿）
#  来源：五福v6.6 ETF 池属性行业分类文档（74 只，剔除 A 股宽基 12 只 → 62 只 + 粮食ETF = 63 只）
#  (2026-09 补：海外美股生物科技 2 只 + 大数据ETF 1 只 → 66 只，与五福/咕咕嘎嘎实盘池对齐)
#  (tushare代码, 名称, 大属性, 子行业)
# ═══════════════════════════════════════════════
ETF_POOL = [
    # ── 大宗商品（5）──
    ("518880.SH", "黄金ETF", "大宗商品", "贵金属"),
    ("161226.SZ", "国投白银LOF", "大宗商品", "贵金属"),
    ("501018.SH", "南方原油", "大宗商品", "能源"),
    ("159985.SZ", "豆粕ETF", "大宗商品", "农产品"),
    ("159698.SZ", "粮食ETF", "大宗商品", "农产品"),
    ("159980.SZ", "有色期货ETF", "大宗商品", "有色期货"),
    # ── 海外市场（5）──
    ("513310.SH", "中韩芯片", "海外", "半导体"),
    ("513100.SH", "纳指ETF", "海外", "美股指数"),
    ("159502.SZ", "标普生物科技ETF", "海外", "美股生物科技"),
    ("513290.SH", "纳指生物科技ETF", "海外", "美股生物科技"),
    ("513520.SH", "日经ETF", "海外", "日本"),
    ("513030.SH", "德国ETF", "海外", "德国"),
    ("520830.SH", "沙特ETF", "海外", "沙特"),
    # ── 港股（10）──
    ("513090.SH", "香港证券", "港股", "证券"),
    ("513120.SH", "HK创新药", "港股", "创新药"),
    ("513180.SH", "恒指科技", "港股", "科技"),
    ("513330.SH", "恒生互联", "港股", "互联网"),
    ("513750.SH", "港股非银", "港股", "非银金融"),
    ("159605.SZ", "中概互联", "港股", "互联网"),
    ("513630.SH", "香港红利", "港股", "红利"),
    ("159323.SZ", "港股通汽车", "港股", "汽车"),
    ("510900.SH", "恒生中国", "港股", "指数"),
    ("513970.SH", "恒生消费", "港股", "消费"),
    # ── 行业主题（42）──
    ("159516.SZ", "半导体设备", "行业", "半导体"),
    ("512480.SH", "半导体", "行业", "半导体"),
    ("159995.SZ", "芯片ETF", "行业", "半导体"),
    ("515880.SH", "通信ETF", "行业", "通信"),
    ("159819.SZ", "人工智能", "行业", "人工智能"),
    ("159852.SZ", "软件ETF", "行业", "软件"),
    ("516510.SH", "云计算", "行业", "软件"),
    ("515400.SH", "大数据ETF", "行业", "软件"),
    ("159998.SZ", "计算机", "行业", "软件"),
    ("159206.SZ", "卫星ETF", "行业", "军工"),
    ("512660.SH", "军工ETF", "行业", "军工"),
    ("159992.SZ", "创新药", "行业", "医药"),
    ("159883.SZ", "医疗器械", "行业", "医药"),
    ("512880.SH", "证券ETF", "行业", "金融"),
    ("512800.SH", "银行ETF", "行业", "金融"),
    ("159851.SZ", "金融科技", "行业", "金融"),
    ("159755.SZ", "电池ETF", "行业", "新能源"),
    ("159840.SZ", "锂电池", "行业", "新能源"),
    ("516160.SH", "新能源", "行业", "新能源"),
    ("515030.SH", "新汽车", "行业", "新能源"),
    ("515790.SH", "光伏ETF", "行业", "光伏电力"),
    ("159326.SZ", "电网设备", "行业", "光伏电力"),
    ("159611.SZ", "电力ETF", "行业", "光伏电力"),
    ("159870.SZ", "化工ETF", "行业", "资源"),
    ("512400.SH", "有色ETF", "行业", "资源"),
    ("561360.SH", "石油ETF", "行业", "资源"),
    ("515220.SH", "煤炭ETF", "行业", "煤炭钢铁"),
    ("515210.SH", "钢铁ETF", "行业", "煤炭钢铁"),
    ("512200.SH", "地产ETF", "行业", "煤炭钢铁"),
    ("512690.SH", "酒ETF", "行业", "消费"),
    ("159928.SZ", "消费ETF", "行业", "消费"),
    ("515170.SH", "食品饮料", "行业", "消费"),
    ("159766.SZ", "旅游ETF", "行业", "消费"),
    ("159825.SZ", "农业ETF", "行业", "消费"),
    ("512890.SH", "红利低波", "行业", "红利"),
    ("517520.SH", "黄金股", "行业", "红利"),
    ("562500.SH", "机器人", "行业", "高端制造"),
    ("159732.SZ", "消费电子", "行业", "高端制造"),
    ("159667.SZ", "工业母机", "行业", "高端制造"),
    ("159869.SZ", "游戏ETF", "行业", "传媒"),
    ("512980.SH", "传媒ETF", "行业", "传媒"),
    ("516190.SH", "文娱ETF", "行业", "传媒"),
    ("513360.SH", "教育ETF", "行业", "传媒"),
]

# 份额折算脏点阈值：ETF 单日涨跌上限 ±10%（QDII 跨境可更大），>25% 必为折算
SPLIT_RET_THRESHOLD = 0.25
# 返回最近 K 线根数（60 根展示 + 均线预热余量）
KLINE_LIMIT = 90


def _ma(data, p):
    n = len(data)
    if n < p:
        return [None] * n
    result = np.convolve(data, np.ones(p) / p, mode="valid")
    pad = [None] * (n - len(result))
    # 4 位小数：ETF 价格低（0.5~3元），2 位小数会被量化成阶梯状
    return pad + [round(float(v), 4) for v in result]


def _gugu_angles(closes, n):
    """咕咕嘎嘎斜率角度序列 A_n（度°两日平滑），与趋势分析页一致"""
    m = len(closes)
    out = [None] * m
    if m < n + 3:
        return out
    ma = np.full(m, np.nan)
    for i in range(n - 1, m):
        ma[i] = float(np.mean(closes[i - n + 1:i + 1]))
    ang = np.full(m, np.nan)
    for i in range(n, m):
        if ma[i - 1] > 0 and not np.isnan(ma[i]) and not np.isnan(ma[i - 1]):
            k = np.log(ma[i] / ma[i - 1])
            ang[i] = np.arctan(k * 100) * 57.2958
    for i in range(n + 1, m):
        if not np.isnan(ang[i]) and not np.isnan(ang[i - 1]):
            out[i] = round(float((ang[i] + ang[i - 1]) / 2.0), 3)
    return out


def _adjust_split(closes):
    """前复权处理份额折算：|ret|>25% 视为折算点，折算日之前价格 ÷ factor"""
    closes = closes.copy()
    for i in range(len(closes) - 1, 0, -1):
        if closes[i - 1] > 0 and abs(closes[i] / closes[i - 1] - 1) > SPLIT_RET_THRESHOLD:
            factor = closes[i] / closes[i - 1]
            closes[:i] = closes[:i] / factor
    return closes


def _fetch_one(ts, item):
    """拉取单只 ETF：前复权日线 + MA + 斜率"""
    code, name, attr, ind = item
    try:
        end = datetime.now()
        start = end - timedelta(days=180)
        df = ts.fund_daily(
            ts_code=code,
            start_date=start.strftime("%Y%m%d"),
            end_date=end.strftime("%Y%m%d"),
        )
        if df is None or df.empty:
            return None
        df = df.sort_values("trade_date").reset_index(drop=True)

        op = df["open"].values.astype(float)
        hi = df["high"].values.astype(float)
        lo = df["low"].values.astype(float)
        cl = df["close"].values.astype(float)

        # 份额折算前复权（重算 OHLC，保持均线/斜率连续）
        factor_series = cl / _adjust_split(cl)
        adj = _adjust_split(cl)
        op = op / factor_series
        hi = hi / factor_series
        lo = lo / factor_series
        cl = adj

        # 截取最近 KLINE_LIMIT 根
        n_all = len(cl)
        s = max(0, n_all - KLINE_LIMIT)
        dates = df["trade_date"].tolist()[s:]
        op, hi, lo, cl = op[s:], hi[s:], lo[s:], cl[s:]

        # 均线 1/5/10/20
        ma1 = _ma(cl, 1)
        ma5 = _ma(cl, 5)
        ma10 = _ma(cl, 10)
        ma20 = _ma(cl, 20)

        # 咕咕嘎嘎斜率 A5/A10/A20/A30 完整序列（与趋势页 chart.slope 结构一致，供副图绘制）
        slope = {f"a{p}": _gugu_angles(cl, p) for p in (5, 10, 20, 30)}

        # 当日涨跌（复权后收盘价计算，避免折算日 pct_chg 失真）
        change_pct = None
        if len(cl) >= 2:
            change_pct = round((cl[-1] / cl[-2] - 1) * 100, 2)

        # 5/10/20 日涨幅（复权后收盘价）
        def _ret(days: int):
            if len(cl) > days and cl[-1 - days] > 0:
                return round((cl[-1] / cl[-1 - days] - 1) * 100, 2)
            return None

        return {
            "code": code.split(".")[0],
            "name": name,
            "attr": attr,
            "industry": ind,
            "price": round(float(cl[-1]), 3),
            "change_pct": change_pct,
            "gain_5d": _ret(5),
            "gain_10d": _ret(10),
            "gain_20d": _ret(20),
            "latest_date": dates[-1] if dates else "",
            "slope": slope,
            "dates": dates,
            "open": [round(float(v), 4) for v in op],
            "high": [round(float(v), 4) for v in hi],
            "low": [round(float(v), 4) for v in lo],
            "close": [round(float(v), 4) for v in cl],
            "ma1": ma1,
            "ma5": ma5,
            "ma10": ma10,
            "ma20": ma20,
        }
    except Exception as e:
        logger.warning(f"sector fetch failed {code} {name}: {e}")
        return None


@router.get("/overview")
def sector_overview(force: bool = False):
    """板块 ETF 总览（按天文件缓存，缓存一天；force=1 强制重拉并覆盖缓存）"""
    today_str = datetime.now().strftime("%Y%m%d")
    cache_file = CACHE_DIR / f"{CACHE_PREFIX}{today_str}.json"

    if cache_file.exists() and not force:
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    ts = get_client()
    cards = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futures = {ex.submit(_fetch_one, ts, item): item for item in ETF_POOL}
        for fut in as_completed(futures):
            card = fut.result()
            if card:
                cards.append(card)

    result = {
        "date": today_str,
        "total": len(cards),
        "pool": len(ETF_POOL),
        "stocks": cards,
    }
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
    except Exception as e:
        logger.warning(f"sector cache write failed: {e}")
    return result
