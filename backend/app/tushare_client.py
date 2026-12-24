"""
Tushare 数据客户端 — 统一封装层

所有 tushare API 调用集中在这里管理：
- Token 初始化
- 代码格式转换（600519 → 600519.SH/.SZ，自动匹配）
- 请求重试与错误处理
- 统一缓存支持

使用方式：
    from app.tushare_client import ts_client
    df = ts_client.daily(ts_code="600519.SH", start_date="20250101", end_date="20250613")
"""

import os
import time
import random
import logging
import threading
from typing import Optional, List
from datetime import datetime, timedelta

import pandas as pd
import tushare as ts
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# 加载环境变量（兼容直接调用和 FastAPI 启动两种场景）
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))

# ── 交易所后缀映射 ──────────────────────────
# 上交所: 600, 601, 603, 605, 688(科创板)
# 深交所: 000, 001, 002, 003, 300(创业板), 301
# 北交所: 43/83/87 老码 + 92 新码(2024-10 起新上市)；前缀匹配顺序 SH/SZ/BJ 无冲突
SZ_PREFIXES = ("000", "001", "002", "003", "300", "301")
SH_PREFIXES = ("600", "601", "603", "605", "688")
BJ_PREFIXES = ("43", "83", "87", "92")


def _normalize_tscode(code: str) -> str:
    """
    将股票代码转为 tuShare 标准格式 600519.SH / 000001.SZ。
    支持多种输入格式：
        "600519"      → "600519.SH"
        "000001.SZ"   → "000001.SZ"
        "000001"      → "000001.SZ"
        "600519.SH"   → "600519.SH"
        "300750"      → "300750.SZ"
    """
    code = code.strip().upper()
    if "." in code:
        # 已有后缀，确保字母大写
        parts = code.split(".")
        if len(parts) == 2:
            return f"{parts[0]}.{parts[1].upper()}"
    # 无后缀，自动匹配
    if code.startswith(SH_PREFIXES):
        return f"{code}.SH"
    elif code.startswith(SZ_PREFIXES):
        return f"{code}.SZ"
    elif code.startswith(BJ_PREFIXES):
        return f"{code}.BJ"
    else:
        # 默认深交所
        logger.warning(f"未知代码前缀: {code}，默认添加 .SZ")
        return f"{code}.SZ"


def _strip_tscode(ts_code: str) -> str:
    """将 600519.SH 转回 600519"""
    return ts_code.split(".")[0]


class TushareClient:
    """Tushare 数据客户端封装"""

    def __init__(self, token: Optional[str] = None):
        self.token = token or os.getenv("TUSHARE_TOKEN")
        if not self.token:
            raise ValueError(
                "TUSHARE_TOKEN 未设置！请配置在 .env 中或传到构造函数。 "
                "注册地址: https://tushare.pro/register"
            )
        ts.set_token(self.token)
        self.pro = ts.pro_api()

        # ── 限速器（tushare 限制 500次/分钟，设定上限 480次/分钟） ──
        self._lock = threading.Lock()
        # 预填 470 个时间戳，避免冷启动瞬间打满限频
        now = time.time()
        interval = 60.0 / 480  # ~0.125s 一个间隔
        self._call_timestamps = [now - 60 + i * interval for i in range(470)]
        self._rate_limit = 480  # 每分钟最多 480 次
        self._rate_window = 60  # 窗口 60 秒

        # ── 内存缓存（同一进程内避免重复请求） ──
        self._mem_cache: dict = {}
        self._mem_cache_ttl: int = 300  # 内存缓存 5 分钟

        # 请求计数器，用于调试
        self._call_count = 0
        logger.info(f"TushareClient 初始化完成 (token: {self.token[:8]}...)")

    def wait_for_rate_limit(self):
        """公开限速方法，供直接调用 ts.pro 的代码使用"""
        self._wait_for_rate_limit()

    def _wait_for_rate_limit(self):
        """令牌桶限速：确保每分钟不超过 _rate_limit 次"""
        with self._lock:
            now = time.time()
            # 移除窗口外的记录
            cutoff = now - self._rate_window
            self._call_timestamps = [t for t in self._call_timestamps if t > cutoff]

            if len(self._call_timestamps) >= self._rate_limit:
                # 需要等待最早的调用过期
                oldest = self._call_timestamps[0]
                wait = oldest + self._rate_window - now + 0.1  # +0.1s 缓冲
                if wait > 0:
                    logger.debug(f"限速等待 {wait:.1f}s ({len(self._call_timestamps)}/{self._rate_limit})")
                    time.sleep(wait)
                    # 再次清理
                    self._call_timestamps = [t for t in self._call_timestamps if t > time.time() - self._rate_window]

            self._call_timestamps.append(time.time())

    def _log_call(self, api_name: str, **kwargs):
        """记录 API 调用"""
        self._call_count += 1
        params = ", ".join(f"{k}={v}" for k, v in kwargs.items() if v)
        logger.debug(f"[tushare#{self._call_count}] {api_name}({params})")

    def _safe_call(self, api_name: str, max_retries: int = 3, **kwargs) -> Optional[pd.DataFrame]:
        """
        安全调用 tushare API，带限速 + 重试。
        返回 DataFrame 或 None（失败时）。
        """
        for attempt in range(max_retries):
            try:
                # 限速
                self._wait_for_rate_limit()

                self._log_call(api_name, **kwargs)
                fn = getattr(self.pro, api_name, None)
                if fn is None:
                    logger.error(f"tushare 无此 API: {api_name}")
                    return None
                df = fn(**{k: v for k, v in kwargs.items() if v is not None})
                if df is not None and not df.empty:
                    return df
                if attempt < max_retries - 1:
                    delay = (2 ** attempt) + random.uniform(0.1, 1.0)
                    logger.warning(f"{api_name} 返回空数据，{delay:.1f}s 后重试 ({attempt+1}/{max_retries})")
                    time.sleep(delay)
            except Exception as e:
                if "频率超限" in str(e):
                    logger.warning(f"触发限频，等待 3s 后重试...")
                    time.sleep(3)
                    continue
                if attempt < max_retries - 1:
                    delay = (2 ** attempt) + random.uniform(0.5, 2.0)
                    logger.warning(f"{api_name} 失败: {e}，{delay:.1f}s 后重试 ({attempt+1}/{max_retries})")
                    time.sleep(delay)
                else:
                    logger.error(f"{api_name} 最终失败: {e}")
        return None

    # ═════════════════════════════════════════╗
    #  股票基础信息                               ║
    # ═════════════════════════════════════════╝

    def stock_basic(self) -> Optional[pd.DataFrame]:
        """获取全市场股票列表（含代码、名称、行业、上市日期等）"""
        return self._safe_call("stock_basic", exchange="", list_status="L", fields=[
            "ts_code", "symbol", "name", "area", "industry",
            "market", "list_date", "is_hs"
        ])

    # ═════════════════════════════════════════╗
    #  行情数据                                  ║
    # ═════════════════════════════════════════╝

    def daily(self, ts_code: str = "", trade_date: str = "",
              start_date: str = "", end_date: str = "") -> Optional[pd.DataFrame]:
        """
        获取个股日线行情（带内存缓存）。
        ts_code: "600519.SH" 或 "600519"（自动加后缀）
        trade_date: "20250613"
        start_date/end_date: 区间
        """
        ts_code = _normalize_tscode(ts_code) if ts_code else ""

        # 内存缓存 key（按参数）
        cache_key = f"daily_{ts_code}_{start_date}_{end_date}_{trade_date}"
        now = time.time()
        with self._lock:
            if cache_key in self._mem_cache:
                entry = self._mem_cache[cache_key]
                if now - entry["ts"] < self._mem_cache_ttl:
                    logger.debug(f"内存缓存命中: {cache_key}")
                    return entry["data"]

        df = self._safe_call("daily", ts_code=ts_code, trade_date=trade_date,
                              start_date=start_date, end_date=end_date)
        # 写入内存缓存
        if df is not None:
            with self._lock:
                self._mem_cache[cache_key] = {"ts": now, "data": df}
                # 限制缓存大小
                if len(self._mem_cache) > 10000:
                    old_keys = sorted(self._mem_cache.keys(),
                                      key=lambda k: self._mem_cache[k]["ts"])[:2000]
                    for k in old_keys:
                        del self._mem_cache[k]
        return df

    def daily_basic(self, ts_code: str = "", trade_date: str = "",
                    start_date: str = "", end_date: str = "") -> Optional[pd.DataFrame]:
        """
        每日交易所公开的基本面数据（PE/PB/换手率/流通市值等）。
        适合做 S 维度（市值）和 I 维度（换手率）。
        """
        ts_code = _normalize_tscode(ts_code) if ts_code else ""
        return self._safe_call("daily_basic", ts_code=ts_code, trade_date=trade_date,
                                start_date=start_date, end_date=end_date)

    def stk_mins(self, ts_code: str = "", freq: str = "5min",
                  start_date: str = "", end_date: str = "") -> Optional[pd.DataFrame]:
        """分钟级K线数据"""
        ts_code = _normalize_tscode(ts_code) if ts_code else ""
        return self._safe_call("stk_mins", ts_code=ts_code, freq=freq,
                                start_date=start_date, end_date=end_date)

    def fund_daily(self, ts_code: str = "", trade_date: str = "",
                   start_date: str = "", end_date: str = "") -> Optional[pd.DataFrame]:
        """
        ETF/基金日线行情（tushare daily 对 ETF 返回空，需用 fund_daily 兜底）。
        注意：返回为未复权数据，份额折算日 close 会跳变，读取方需自行前复权。
        """
        ts_code = _normalize_tscode(ts_code) if ts_code else ""
        return self._safe_call("fund_daily", ts_code=ts_code, trade_date=trade_date,
                                start_date=start_date, end_date=end_date)

    def batch_daily(self, codes: List[str], start_date: str, end_date: str) -> dict:
        """
        批量获取多只股票的日线行情。
        返回 {code: DataFrame} 字典。
        """
        result = {}
        for code in codes:
            df = self.daily(ts_code=code, start_date=start_date, end_date=end_date)
            if df is not None and not df.empty:
                result[code] = df
        return result

    def stock_daily_batch_spot(self, trade_date: str = "") -> Optional[pd.DataFrame]:
        """
        获取全市场 A 股某交易日的基础面数据（类似 akshare 的 stock_zh_a_spot_em）。
        实际调用 daily_basic，但按 trade_date 取全市场。
        """
        return self._safe_call("daily_basic", trade_date=trade_date or datetime.now().strftime("%Y%m%d"))

    # ═════════════════════════════════════════╗
    #  财务数据                                  ║
    # ═════════════════════════════════════════╝

    def income(self, ts_code: str, start_date: str = "",
               end_date: str = "", period: str = "") -> Optional[pd.DataFrame]:
        """
        利润表（季频）。
        用于 C 维度：扣非净利润同比。
        关键字段: np_cut（扣非净利润）
        """
        ts_code = _normalize_tscode(ts_code)
        return self._safe_call("income", ts_code=ts_code,
                                start_date=start_date, end_date=end_date,
                                period=period)

    def fina_indicator(self, ts_code: str, start_date: str = "",
                       end_date: str = "", period: str = "") -> Optional[pd.DataFrame]:
        """
        财务指标数据。
        用于 A 维度：roe（净资产收益率）
        """
        ts_code = _normalize_tscode(ts_code)
        return self._safe_call("fina_indicator", ts_code=ts_code,
                                start_date=start_date, end_date=end_date,
                                period=period)

    def fina_mainbz(self, ts_code: str, start_date: str = "",
                    end_date: str = "") -> Optional[pd.DataFrame]:
        """主营业务构成"""
        ts_code = _normalize_tscode(ts_code)
        return self._safe_call("fina_mainbz", ts_code=ts_code,
                                start_date=start_date, end_date=end_date)

    # ═════════════════════════════════════════╗
    #  指数数据                                  ║
    # ═════════════════════════════════════════╝

    def index_daily(self, ts_code: str = "000300.SH",
                    start_date: str = "", end_date: str = "") -> Optional[pd.DataFrame]:
        """
        指数日线行情。
        默认沪深300 (000300.SH)
        其他: 000001.SH(上证), 399001.SZ(深成), 399006.SZ(创业板)
        """
        ts_code = _normalize_tscode(ts_code)
        return self._safe_call("index_daily", ts_code=ts_code,
                                start_date=start_date, end_date=end_date)

    # ═════════════════════════════════════════╗
    #  新闻舆情                                  ║
    # ═════════════════════════════════════════╝

    def news(self, src: str = "", start_date: str = "", end_date: str = "",
             limit: int = 10) -> Optional[pd.DataFrame]:
        """
        新闻快讯。
        src: 数据源（如 "sina"），为空则默认
        """
        return self._safe_call("news", src=src, start_date=start_date,
                                end_date=end_date, limit=limit)

    def major_news(self, start_date: str = "", end_date: str = "",
                   limit: int = 10) -> Optional[pd.DataFrame]:
        """重大新闻"""
        return self._safe_call("major_news", start_date=start_date,
                                end_date=end_date, limit=limit)

    # ═════════════════════════════════════════╗
    #  港股 / 美股                               ║
    # ═════════════════════════════════════════╝

    def hk_daily(self, ts_code: str = "", start_date: str = "",
                 end_date: str = "") -> Optional[pd.DataFrame]:
        return self._safe_call("hk_daily", ts_code=ts_code,
                                start_date=start_date, end_date=end_date)

    def us_daily(self, ts_code: str = "", start_date: str = "",
                 end_date: str = "") -> Optional[pd.DataFrame]:
        return self._safe_call("us_daily", ts_code=ts_code,
                                start_date=start_date, end_date=end_date)

    # ═════════════════════════════════════════╗
    #  宏观经济                                  ║
    # ═════════════════════════════════════════╝

    def shibor(self, start_date: str = "", end_date: str = "") -> Optional[pd.DataFrame]:
        return self._safe_call("shibor", start_date=start_date, end_date=end_date)

    def cn_gdp(self) -> Optional[pd.DataFrame]:
        return self._safe_call("cn_gdp")

    def cn_cpi(self, start_date: str = "", end_date: str = "") -> Optional[pd.DataFrame]:
        return self._safe_call("cn_cpi", start_date=start_date, end_date=end_date)

    # ═════════════════════════════════════════╗
    #  板块 / 概念                                ║
    # ═════════════════════════════════════════╝

    def ths_index(self) -> Optional[pd.DataFrame]:
        """同花顺概念板块列表"""
        return self._safe_call("ths_index")

    def ths_member(self, ts_code: str = "") -> Optional[pd.DataFrame]:
        """同花顺概念板块成分股"""
        return self._safe_call("ths_member", ts_code=ts_code)

    # ═════════════════════════════════════════╗
    #  工具方法                                  ║
    # ═════════════════════════════════════════╝

    def code_to_tscode(self, code: str) -> str:
        """将 600519 转 600519.SH，带有效性验证"""
        return _normalize_tscode(code)

    def trade_cal(self, start_date: str, end_date: str) -> Optional[pd.DataFrame]:
        """获取交易日历"""
        return self._safe_call("trade_cal", exchange="SSE",
                                start_date=start_date, end_date=end_date)

    def latest_trade_date(self) -> str:
        """获取最近一个交易日（格式: YYYYMMDD）"""
        today = datetime.now().strftime("%Y%m%d")
        # 先试今天
        df = self._safe_call("trade_cal", exchange="SSE",
                              start_date=today, end_date=today)
        if df is not None and not df.empty:
            row = df.iloc[0]
            if row.get("is_open") == 1:
                return today
        # 往前找最近交易日
        start = (datetime.now() - timedelta(days=10)).strftime("%Y%m%d")
        df = self._safe_call("trade_cal", exchange="SSE",
                              start_date=start, end_date=today)
        if df is not None and not df.empty:
            cal = df[df["is_open"] == 1].sort_values("cal_date", ascending=False)
            if not cal.empty:
                return cal.iloc[0]["cal_date"]
        return today

    @property
    def call_count(self) -> int:
        return self._call_count


# ── 全局单例 ─────────────────────────────────
_ts_client: Optional[TushareClient] = None


def get_client() -> TushareClient:
    """获取全局 TushareClient 单例"""
    global _ts_client
    if _ts_client is None:
        _ts_client = TushareClient()
    return _ts_client


# 方便导入
ts_client = get_client()
