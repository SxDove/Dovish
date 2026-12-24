"""
同花顺 K线客户端 — 独立直连 d.10jqka.com.cn（a-stock skill 的「同花顺」备胎源）

本模块不依赖 tushare / akshare，仅用同花顺公开 HTTP 接口（零鉴权，仅需 UA）。
数据源实测（2026-09 验证，代码：上证指数 = hs_1A0001）：

  GET https://d.10jqka.com.cn/v6/line/hs_{code}/{period}/last.js

  period 码（d.10jqka.com.cn/v6/line/ 分类，非"分钟数"）：
    01 = 日线    -> total≈8719（1990 至今），单接口只回尾部 140 段 ≈ 近 8 个月
    11 = 周线    -> 单接口一次给全量 ≈ 1813 段（1990 至今）
    21 = 月线    -> 单接口一次给全量
    30 = 5分钟线 -> 每天 48 根（09:35~11:30 + 13:05~15:00），单接口只回尾部 140 段 ≈ 近 3 个交易日
    60 = 1分钟线 -> 每天 240 根，单接口只回尾部 140 段 ≈ 近 1 个交易日

  ⚠️ last.js 固定只回尾部 140 段，`page`/`start` 等 query 参数实测无效（不可翻页/回拨）。
  字段（每段逗号分隔）：日期时间, 开, 最高, 最低, 收, 成交量(手), 成交额(元), 换手率, ...
  返回的 "data" 是 JSONP 字符串（以 ; 分隔的 CSV 行），需双层解析。

指数代码映射（a-stock skill 的市场前缀规则）：
    上证指数 = hs_1A0001（首字 1A = 上证）
    深证成指 = hs_399001、沪深300 = hs_000300
    个股 600519 = hs_600519（首字 6 沪 / 0,3 深）
"""

import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import requests

logger = logging.getLogger(__name__)

_UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Referer": "https://www.10jqka.com.cn/",
}

THS_KLINE_BASE = "https://d.10jqka.com.cn/v6/line/hs_{code}/{period}/last.js"

# 已知的指数 → 同花顺代码映射（沪指首字 1A，深指/沪深300 用 3/0 开头）
INDEX_CODE_MAP = {
    "000001.SH": "1A0001",   # 上证指数
    "399001.SZ": "399001",   # 深证成指
    "000300.SH": "000300",   # 沪深300
    "000016.SH": "000016",   # 上证50
    "000905.SH": "000905",   # 中证500
}

# 常用周期码
PERIOD_DAILY = "01"
PERIOD_WEEKLY = "11"
PERIOD_MONTHLY = "21"
PERIOD_M5 = "30"   # 5 分钟线，每天 48 根
PERIOD_M1 = "60"   # 1 分钟线，每天 240 根


def norm_ths_index_code(ts_code: str) -> str:
    """tushare 风格 ts_code（000001.SH）→ 同花顺 K线 code。

    已知指数走映射表；其余尽量保留数字主体（个股按 ticker 归一化）。
    """
    if ts_code and ts_code in INDEX_CODE_MAP:
        return INDEX_CODE_MAP[ts_code]
    return (ts_code or "").split(".")[0]


def _decode_jsonp(text: str) -> dict:
    """剥掉 JSONP 壳（name(...)），返回里面真正的 dict。"""
    try:
        start = text.index("(") + 1
        end = text.rindex(")")
        return json.loads(text[start:end])
    except Exception as e:
        logger.warning(f"同花顺 JSONP 解码失败: {e}")
        raise ValueError(f"同花顺返回非预期 JSONP: {text[:80]}")


def parse_line_data(raw_data: str) -> list[dict]:
    """把 JSONP 的 data 字符串（以 ; 分隔的 CSV 行）解析成 dict 列表。

    每段字段：日期时间, 开, 最高, 最低, 收, 量(手), 额(元), 换手率, ...
    """
    rows = []
    for seg in (raw_data or "").strip().split(";"):
        seg = seg.strip()
        if not seg:
            continue
        p = seg.split(",")
        try:
            rows.append({
                "dt": p[0],
                "open": float(p[1]) if p[1] else None,
                "high": float(p[2]) if p[2] else None,
                "low": float(p[3]) if p[3] else None,
                "close": float(p[4]) if p[4] else None,
                "vol": float(p[5]) if p[5] else None,
                "amount": float(p[6]) if p[6] else None,
            })
        except Exception:
            continue
    return rows


class ThsKlineClient:
    """同花顺 K线客户端：带基础限速 + 进程内缓存。"""

    def __init__(self, min_interval: float = 0.35):
        self._lock = threading.Lock()
        self._last_req = 0.0
        self._min_interval = min_interval
        self._mem_cache: dict = {}
        self._mem_cache_ttl = 120  # 秒

    def _throttle(self):
        with self._lock:
            now = time.time()
            wait = self._last_req + self._min_interval - now
            if wait > 0:
                time.sleep(wait)
            self._last_req = time.time()

    def fetch(self, ts_code: str, period: str, force: bool = False) -> list[dict]:
        """拉取某标的一段 K线。ts_code 用 tushare 风格（000001.SH），period 用上面 PERIOD_* 常量。"""
        ths_code = norm_ths_index_code(ts_code)
        url = THS_KLINE_BASE.format(code=ths_code, period=period)
        cache_key = f"{ths_code}:{period}"
        if not force and cache_key in self._mem_cache:
            age = time.time() - self._mem_cache_time.get(cache_key, 0)
            if age < self._mem_cache_ttl:
                return self._mem_cache[cache_key]

        self._throttle()
        resp = requests.get(url, headers=_UA, timeout=25)
        resp.raise_for_status()
        obj = _decode_jsonp(resp.text)
        rows = parse_line_data(obj.get("data", ""))
        if force or True:
            self._mem_cache[cache_key] = rows
            self._mem_cache_time = getattr(self, "_mem_cache_time", {})
            self._mem_cache_time[cache_key] = time.time()
        return rows

    def fetch_daily(self, ts_code: str = "000001.SH", force: bool = False):
        """日线（尾部≈近 8 个月）。"""
        return self.fetch(ts_code, PERIOD_DAILY, force)

    def fetch_m5(self, ts_code: str = "000001.SH", force: bool = False):
        """5 分钟线（尾部≈近 3 个交易日，每天 48 根）。"""
        return self.fetch(ts_code, PERIOD_M5, force)


_ths_client: Optional[ThsKlineClient] = None


def get_ths_client() -> ThsKlineClient:
    global _ths_client
    if _ths_client is None:
        _ths_client = ThsKlineClient()
    return _ths_client


ths_client = get_ths_client()
