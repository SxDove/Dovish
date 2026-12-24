"""
CANSLIM 选股计算服务

基于 tushare 数据源（主），akshare 降级备用。
完全对齐 PTrade 版逻辑：

    流程: 全市场行情 → 过滤ST/停牌/688/300
          → RPS 全市场排名（~3500只）
          → 流通市值过滤 50~500亿
          → 财务数据获取（C/A维度）
          → K线形态分析（N维度，全部候选股）
          → M维度大势判断
          → 七维度逐只打分
          → 排序返回 ≥5 分全部结果

使用说明：
    result = canslim_screen()
    # 返回 {"stocks": [...], "meta": {...}, "cached_at": "..."}
"""

import time
import json
import logging
import threading
import concurrent.futures
from functools import partial
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from pathlib import Path

logger = logging.getLogger(__name__)

from app.tushare_client import get_client, _normalize_tscode, _strip_tscode

# ─── 缓存 ─────────────────────────────────
CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "cache"
CACHE_TTL = 86400 * 3  # 3 天（按日期缓存，同一天不重算）


def _cache_file_for(date_str: str = None) -> Path:
    if date_str is None:
        date_str = datetime.now().strftime("%Y%m%d")
    return CACHE_DIR / f"canslim_{date_str}.json"


def list_cache_dates() -> list:
    import json as _json
    now = time.time()
    results = []
    if not CACHE_DIR.exists():
        return results
    for f in sorted(CACHE_DIR.glob("canslim_*.json"), reverse=True):
        date_str = f.stem.replace("canslim_", "")
        try:
            age = now - f.stat().st_mtime
            if age < CACHE_TTL:
                with open(f, "r", encoding="utf-8") as fh:
                    data = _json.load(fh)
                results.append({
                    "date": date_str,
                    "elapsed": data.get("meta", {}).get("elapsed", 0),
                    "count": len(data.get("stocks", [])),
                    "total": data.get("meta", {}).get("total_screened", 0),
                    "cached_at": data.get("meta", {}).get("cached_at", ""),
                })
            else:
                # 过期文件直接删除
                f.unlink(missing_ok=True)
        except Exception:
            f.unlink(missing_ok=True)
            continue
    return results


_PROGRESS = {"step": "idle", "pct": 0, "message": ""}


def get_progress() -> dict:
    return dict(_PROGRESS)


def _update_progress(step: str, pct: int, message: str):
    _PROGRESS.update({"step": step, "pct": min(pct, 100), "message": message})
    logger.info(f"[{pct}%] {message}")


# ─── 参数 ─────────────────────────────────
MIN_MARKET_CAP = 50e8       # 50 亿（流通市值）
MAX_MARKET_CAP = 500e8      # 500 亿
RPS_WINDOW = 250
RPS_THRESHOLD = 80
NEAR_HIGH_THRESHOLD = 0.85
I_MOMENTUM_THRESHOLD = 0.2    # I: 25日动量得分 ≥ 0.2 亮灯
C_GROWTH_MIN = 25           # C: 扣非净利润同比 ≥ 25%
ROE_MIN = 17                # A: ROE ≥ 17%
AVG_GROWTH_MIN = 20         # A: 近3年净利润复合增速 ≥ 20%

# 并行参数
MAX_WORKERS = 8             # tushare 并发线程数（避免触发限流）

# 市值过滤范围（筛选用）
FILTER_MIN_MARKET_CAP = 50e8       # 50 亿
FILTER_MAX_MARKET_CAP = 3000e8     # 3000 亿
# 市值亮灯条件（S维度评分用）
MIN_MARKET_CAP = 50e8       # 50 亿
MAX_MARKET_CAP = 500e8      # 500 亿

# ─── 异步计算线程 ─────────────────────────────
_computation_thread: Optional[threading.Thread] = None
_computation_lock: threading.Lock = threading.Lock()
_computation_busy: bool = False
_computation_done: bool = False
_computation_error: Optional[str] = None


# ─── 异步计算 ─────────────────────────────────


def _background_compute(date_str: str):
    """后台线程运行 CANSLIM 计算（避免 HTTP 超时）"""
    global _computation_busy, _computation_done, _computation_error
    try:
        _update_progress("start", 0, "开始 CANSLIM 全市场扫描（异步后台）...")
        result = _compute_canslim(date_str)
        err = result.get("meta", {}).get("error")
        if err:
            _computation_error = str(err)
            _update_progress("error", 100, f"扫描失败: {err}")
        else:
            _computation_error = None
            _update_progress("done", 100,
                             f"扫描完成！{len(result.get('stocks', []))}只通过，"
                             f"耗时{result['meta'].get('elapsed', 0)}秒")
    except Exception as e:
        _computation_error = str(e)
        _update_progress("error", 100, f"扫描失败: {e}")
        logger.exception(f"后台计算异常: {e}")
    finally:
        _computation_busy = False
        _computation_done = True


def get_computation_status() -> dict:
    """返回当前异步计算状态"""
    return {
        "busy": _computation_busy,
        "done": _computation_done,
        "error": _computation_error,
        "progress": dict(_PROGRESS),
    }


def start_background_compute(date_str: str = None) -> dict:
    """启动后台计算，返回初始状态"""
    global _computation_thread, _computation_busy, _computation_done, _computation_error

    if _computation_busy:
        return {
            "status": "computing",
            "message": "已有计算任务正在进行中，请稍候...",
            "progress": dict(_PROGRESS),
        }

    if date_str is None:
        date_str = _market_today_str()

    _computation_busy = True
    _computation_done = False
    _computation_error = None
    _update_progress("start", 0, "初始化异步计算...")

    _computation_thread = threading.Thread(
        target=_background_compute,
        args=(date_str,),
        daemon=True,
    )
    _computation_thread.start()

    return {
        "status": "computing",
        "message": "后台扫描已启动（约需3-5分钟）",
        "progress": dict(_PROGRESS),
    }


# ═══════════════════════════════════════════
#  行情数据获取（tushare 主，akshare 备）
# ═══════════════════════════════════════════

def _get_prev_trade_date(date_str: str) -> Optional[str]:
    """获取指定日期的上一个交易日"""
    try:
        from app.tushare_client import get_client as _get_ts
        tc = _get_ts()
        start = (datetime.strptime(date_str, "%Y%m%d") - timedelta(days=10)).strftime("%Y%m%d")
        cal = tc.trade_cal(start_date=start, end_date=date_str)
        if cal is not None and not cal.empty:
            prev = cal[(cal["is_open"] == 1) & (cal["cal_date"] < date_str)].sort_values("cal_date", ascending=False)
            if not prev.empty:
                return prev.iloc[0]["cal_date"]
    except Exception:
        pass
    return None


def _fetch_market_data() -> Optional[pd.DataFrame]:
    """
    获取全市场 A 股数据（含市值、换手率、价格、涨跌幅）。
    主: tushare daily + daily_basic
    备: akshare stock_zh_a_spot_em
    再备: 腾讯财经
    返回 DataFrame，包含列:
        代码, 名称, 最新价, 涨跌幅, 流通市值, 换手率
    """
    ts = get_client()

    # ── 方案1: tushare daily + daily_basic ──
    try:
        trade_date = ts.latest_trade_date()
        logger.info(f"tushare 最新交易日: {trade_date}")

        df_basic = ts.daily_basic(trade_date=trade_date)
        df_daily = ts.daily(trade_date=trade_date)

        # 如果当天行情数据未出（凌晨/盘前），自动回退到上一个交易日
        if (df_basic is None or df_basic.empty) or (df_daily is None or df_daily.empty):
            prev_date = _get_prev_trade_date(trade_date)
            if prev_date:
                logger.info(f"当前交易日 {trade_date} 数据未出，回退到 {prev_date}")
                trade_date = prev_date
                df_basic = ts.daily_basic(trade_date=trade_date)
                df_daily = ts.daily(trade_date=trade_date)

        df_stock = ts.stock_basic()

        if df_basic is not None and not df_basic.empty:
            if df_stock is not None and not df_stock.empty:
                name_map = dict(zip(df_stock["ts_code"], df_stock["name"]))
                industry_map = dict(zip(df_stock["ts_code"], df_stock["industry"]))
                list_date_map = dict(zip(df_stock["ts_code"], df_stock["list_date"]))
            else:
                name_map = {}
                industry_map = {}
                list_date_map = {}

            # 合并 daily + daily_basic
            if df_daily is not None and not df_daily.empty:
                merged = df_daily.merge(df_basic, on="ts_code", how="inner", suffixes=("", "_basic"))
            else:
                merged = df_basic.copy()
                # 没有 daily 时只能提供有限信息
                merged["close"] = 0
                merged["pct_chg"] = 0
                merged["vol"] = 0

            rows = []
            for _, row in merged.iterrows():
                ts_code = row["ts_code"]
                code_part = _strip_tscode(ts_code)
                name = name_map.get(ts_code, "") or row.get("name", "")
                close = float(row.get("close", 0) or 0)
                pct_chg = float(row.get("pct_chg", 0) or 0)
                vol = float(row.get("vol", 0) or 0)
                # tushare 市值单位: 万元 → 转元
                circ_mv = float(row.get("circ_mv") or row.get("circ_mv_basic") or 0) * 1e4
                # tushare turnover_rate 就是百分比（3.33=3.33%）
                turnover = float(row.get("turnover_rate") or row.get("turnover_rate_basic") or 0)
                # 成交额（万元）
                amount = float(row.get("amount", 0) or 0) if "amount" in row or "amount_daily" in row else 0

                list_date = str(list_date_map.get(ts_code, "00000101")) if list_date_map else "00000101"
                rows.append({
                    "代码": code_part,
                    "名称": name,
                    "最新价": close,
                    "涨跌幅": pct_chg,
                    "流通市值": circ_mv,
                    "换手率": turnover,
                    "成交量": vol,
                    "成交额": amount,  # 万元
                    "上市日期": list_date,
                    "行业": str(industry_map.get(ts_code, "")) if industry_map else "",
                })

            if rows:
                df = pd.DataFrame(rows)
                df = df[df["流通市值"] > 0]
                logger.info(f"tushare 行情 OK: {len(df)}只")
                return df

    except Exception as e:
        logger.warning(f"tushare 行情失败: {type(e).__name__}: {e}")

    # ── 方案2: akshare ──
    _update_progress("fetch_spot", 5, "tushare 不可用，切换 akshare...")
    logger.info("降级到 akshare 获取行情...")
    try:
        import akshare as ak
        df = ak.stock_zh_a_spot_em()
        if df is not None and not df.empty:
            logger.info(f"akshare 行情 OK: {len(df)}只")
            # akshare 总市值/流通市值已经是元
            return df.rename(columns={
                "代码": "代码", "名称": "名称", "最新价": "最新价",
                "涨跌幅": "涨跌幅", "流通市值": "流通市值", "换手率": "换手率",
            })
    except Exception as e:
        logger.warning(f"akshare 行情失败: {e}")

    # ── 方案3: 腾讯财经（作为最后兜底） ──
    _update_progress("fetch_spot", 5, "所有主数据源不可用，尝试腾讯财经...")
    try:
        from app.services.canslim_fallback import fetch_from_tencent
        return fetch_from_tencent()
    except ImportError:
        logger.warning("canslim_fallback 模块不存在，使用内置腾讯财经")
        return _fetch_from_tencent()
    except Exception as e:
        logger.error(f"腾讯财经也失败: {e}")

    return None


def _filter_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    通用过滤：ST / 停牌 / 科创板 / 创业板
    """
    df = df[~df['名称'].str.contains('ST|退', na=False)]
    # 停牌过滤（成交量为0或价格为0）
    if '成交量' in df.columns:
        df = df[df['成交量'] > 0]
    df = df[~df['代码'].str.startswith('68')]   # 科创板
    df = df[~df['代码'].str.startswith('30')]   # 创业板
    return df


# ═══════════════════════════════════════════
#  RPS 计算（全市场，并发获取）
# ═══════════════════════════════════════════

def _calc_rps_for_stock(ts_code: str) -> Optional[Tuple[str, float]]:
    """计算单只股票的 250 日涨幅，返回 (code, return)"""
    try:
        from app.tushare_client import get_client
        tc = get_client()
        end = datetime.now()
        start = end - timedelta(days=380)
        df = tc.daily(ts_code=ts_code,
                       start_date=start.strftime("%Y%m%d"),
                       end_date=end.strftime("%Y%m%d"))
        if df is not None and len(df) >= RPS_WINDOW:
            # tushare 数据按 trade_date 降序（最新→最旧），翻转为正序
            close = df['close'].values.astype(float)[::-1]
            ret = (close[-1] - close[-RPS_WINDOW]) / close[-RPS_WINDOW]
            return (_strip_tscode(ts_code), round(float(ret), 6))
    except Exception:
        pass
    return None


def _batch_calc_rps(codes: List[str]) -> Dict[str, float]:
    """
    并发计算全市场 RPS。
    返回 {代码: 250日涨幅}
    """
    ts_codes = []
    ts_code_map = {}  # ts_code → simple_code
    for code in codes:
        tc = _normalize_tscode(code)
        ts_codes.append(tc)
        ts_code_map[tc] = code

    result = {}
    total = len(ts_codes)
    done = 0
    logger.info(f"开始并发计算 RPS: {total}只, {MAX_WORKERS}线程")

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_map = {executor.submit(_calc_rps_for_stock, tc): tc for tc in ts_codes}
        for future in concurrent.futures.as_completed(future_map):
            done += 1
            try:
                r = future.result()
                if r is not None:
                    simple_code, ret = r
                    result[simple_code] = ret
            except Exception:
                pass
            if done % 200 == 0 or done == total:
                logger.info(f"  RPS进度: {done}/{total}")

    logger.info(f"RPS 计算完成: {len(result)}仅有有效数据")
    return result


def _batch_calc_rps_fast(codes: List[str]) -> Dict[str, float]:
    """
    IBD 原版 RPS：三个时间窗口加权。

      窗口   权重
      250日  63%   ← 长期趋势
      125日  21%   ← 中期趋势
      50日   16%   ← 短期动能

    每个窗口各自算涨幅 → 加权平均 → 排百分位。

    API 次数: 4 次（全市场快照，比逐只 1700 次快几百倍）
    """
    from app.tushare_client import get_client as _get_ts
    tc = _get_ts()

    latest = tc.latest_trade_date()
    cal = tc.pro.trade_cal(exchange="SSE",
                            start_date=(datetime.now() - timedelta(days=400)).strftime("%Y%m%d"),
                            end_date=latest)
    if cal is None or cal.empty:
        logger.warning("交易日历为空，回退逐只RPS")
        return _batch_calc_rps(codes)

    trading_days = cal[cal["is_open"] == 1].sort_values("cal_date", ascending=False)
    if len(trading_days) < 251:
        logger.warning(f"交易天数不足({len(trading_days)}), 回退逐只RPS")
        return _batch_calc_rps(codes)

    # 三个时间点
    dates = {
        250: trading_days.iloc[250]["cal_date"],
        125: trading_days.iloc[125]["cal_date"],
        50:  trading_days.iloc[50]["cal_date"],
    }
    logger.info(f"IBD RPS: latest={latest}, 250d={dates[250]}, 125d={dates[125]}, 50d={dates[50]}")

    # 抓全市场快照（4 次 API）
    snapshots = {}
    for label, dt in [("now", latest), ("d250", dates[250]), ("d125", dates[125]), ("d50", dates[50])]:
        tc.wait_for_rate_limit()
        df = tc.pro.daily(trade_date=dt)
        # 当天数据未出时回退到上一个交易日
        if (df is None or df.empty) and label == "now":
            prev = _get_prev_trade_date(dt)
            if prev:
                logger.info(f"RPS 当前日期 {dt} 数据未出，回退到 {prev}")
                dt = prev
                tc.wait_for_rate_limit()
                df = tc.pro.daily(trade_date=dt)
        if df is None or df.empty:
            logger.warning(f"行情为空(trade_date={dt})，回退逐只RPS")
            return _batch_calc_rps(codes)
        snapshots[label] = df[["ts_code", "close"]].rename(columns={"close": f"close_{label}"})

    # 合并四个快照
    merged = snapshots["now"]
    for label in ["d250", "d125", "d50"]:
        merged = merged.merge(snapshots[label], on="ts_code", how="inner")

    # 计算三窗口涨幅 + 加权
    WEIGHTS = {250: 0.63, 125: 0.21, 50: 0.16}
    ret_map = {}
    for _, row in merged.iterrows():
        code = _strip_tscode(row["ts_code"])
        c_now = float(row["close_now"])
        weighted_ret = 0.0
        ok = True
        for days, label in [(250, "d250"), (125, "d125"), (50, "d50")]:
            c_ago = float(row[f"close_{label}"])
            if c_ago <= 0:
                ok = False
                break
            ret = (c_now - c_ago) / c_ago
            weighted_ret += ret * WEIGHTS[days]
        if ok:
            ret_map[code] = round(weighted_ret, 6)

    logger.info(f"IBD RPS 完成: {len(ret_map)}只, 4次API (250/125/50加权)")
    return ret_map


def _compute_near_high_from_rps(codes: List[str], window: int) -> Dict[str, float]:
    """
    从 RPS 已缓存的数据中提取 near_high_ratio（零额外API）。
    RPS 的 daily 数据在 tushare_client 内存缓存中，直接读取。
    """
    from app.tushare_client import get_client as _get_ts
    tc = _get_ts()
    result = {}
    end = datetime.now()
    start = end - timedelta(days=380)
    for code in codes:
        ts_code = _normalize_tscode(code)
        # 命中内存缓存（RPS刚取过）
        df = tc.daily(ts_code=ts_code,
                       start_date=start.strftime("%Y%m%d"),
                       end_date=end.strftime("%Y%m%d"))
        if df is not None and len(df) >= window:
            # 翻转为正序
            close = df['close'].values.astype(float)[::-1]
            high_52w = float(np.max(close[-window:]))
            current = float(close[-1])
            result[code] = current / high_52w if high_52w > 0 else 0
    return result


# ═══════════════════════════════════════════
#  财务数据获取（并发）
# ═══════════════════════════════════════════

def _fetch_financial_single(code: str, max_retries: int = 3) -> Tuple[str, dict]:
    """
    获取单只股票的财务数据。
    返回 (code, {...})，其中 dict 可能包含:
        np_cut_yoy:  扣非净利润同比（C维度）
        roe:         ROE（A维度）
        avg_growth_5yr: 近5年净利润复合增速（A维度）
    """
    ts = get_client()
    ts_code = _normalize_tscode(code)
    result = {}

    # ── C + A 维度：合并 fina_indicator 一次调用 ──
    for attempt in range(max_retries):
        try:
            ts.wait_for_rate_limit()
            # q_profit_yoy 是 tushare 直接算好的季度扣非净利润同比
            df = ts.pro.fina_indicator(ts_code=ts_code, fields="ts_code,end_date,profit_dedt,roe,q_profit_yoy")
            if df is not None and not df.empty:
                df = df.sort_values("end_date", ascending=False)

                # C: q_profit_yoy 取最近一期有效值（最新一季可能还没披露）
                if "q_profit_yoy" in df.columns:
                    for idx in range(len(df)):
                        yoy_val = df.iloc[idx]["q_profit_yoy"]
                        if pd.notna(yoy_val) and yoy_val != 0:
                            result['np_cut_yoy'] = round(float(yoy_val), 2)
                            break

                # A: ROE（用最新年报的全年 ROE，不用单季）
                if "roe" in df.columns:
                    annual = df[df["end_date"].str.endswith("1231")]
                    if not annual.empty:
                        roe_val = annual.iloc[0]["roe"]
                    else:
                        roe_val = df.iloc[0]["roe"]
                    if pd.notna(roe_val):
                        result['roe'] = round(float(roe_val), 2)
            break  # 成功，退出重试循环
        except Exception as e:
            err_str = str(e)
            if "频率" in err_str or "限频" in err_str:
                wait = 3 * (attempt + 1)
                logger.warning(f"fina_indicator 限速 {code}，等待 {wait}s 后重试 ({attempt+1}/{max_retries})")
                time.sleep(wait)
                continue
            if attempt < max_retries - 1:
                logger.debug(f"fina_indicator 失败 {code}: {e}，重试...")
                time.sleep(1)
                continue
            logger.debug(f"fina_indicator 最终失败 {code}: {e}")

    # ── A 维度：近3年净利润复合增速 ──
    # 3年CAGR
    for attempt in range(max_retries):
        try:
            ts.wait_for_rate_limit()
            df_inc = ts.pro.income(ts_code=ts_code, fields="ts_code,end_date,n_income_attr_p")
            if df_inc is not None and not df_inc.empty and "n_income_attr_p" in df_inc.columns:
                annual = df_inc[df_inc["end_date"].str.endswith("1231")].copy()
                if annual.empty:
                    annual = df_inc.copy()
                annual = annual.drop_duplicates(subset="end_date").sort_values("end_date")
                vals = annual["n_income_attr_p"].dropna().values
                # 取近3年年报算CAGR
                if len(vals) >= 4:
                    latest = float(vals[-1])
                    n_years = 3
                    earliest = float(vals[-1 - n_years])
                    if earliest > 0 and latest > 0:
                        cagr = (latest / earliest) ** (1.0 / n_years) - 1
                        result['avg_growth_5yr'] = round(cagr * 100, 2)
                    else:
                        result['cagr_note'] = "净利润为负"
                else:
                    result['cagr_note'] = "暂无数据"
            break  # 成功，退出重试循环
        except Exception as e:
            err_str = str(e)
            if "频率" in err_str or "限频" in err_str:
                wait = 3 * (attempt + 1)
                logger.warning(f"income 限速 {code}，等待 {wait}s 后重试 ({attempt+1}/{max_retries})")
                time.sleep(wait)
                continue
            if attempt < max_retries - 1:
                logger.debug(f"income 失败 {code}: {e}，重试...")
                time.sleep(1)
                continue
            logger.debug(f"income 最终失败 {code}: {e}")

    return code, result


def _batch_fetch_financial(codes: List[str]) -> Dict[str, dict]:
    """并发获取多只股票的财务数据，空结果自动重试一次"""
    result = {}
    total = len(codes)
    done = 0
    logger.info(f"并发获取财务数据: {total}只")

    # 第一轮：并发获取
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_map = {executor.submit(_fetch_financial_single, code): code for code in codes}
        for future in concurrent.futures.as_completed(future_map):
            done += 1
            try:
                code, fin = future.result()
                if fin:
                    result[code] = fin
            except Exception:
                pass
            if done % 100 == 0 or done == total:
                logger.info(f"  财务进度: {done}/{total}")

    # 第二轮：重试空结果的（逐个，避开限流）
    missing = [c for c in codes if c not in result]
    if missing:
        import time as _time
        logger.info(f"财务重试: {len(missing)}只空结果，逐个重取...")
        for idx, code in enumerate(missing):
            _time.sleep(0.3)
            _, fin = _fetch_financial_single(code)
            if fin:
                result[code] = fin
            if (idx + 1) % 50 == 0 or idx == len(missing) - 1:
                recovered = sum(1 for c in missing[:idx+1] if c in result)
                logger.info(f"  重试进度: {idx+1}/{len(missing)}, 补回{recovered}只")

    logger.info(f"财务数据获取完成: {len(result)}/{total}只")
    return result


# ═══════════════════════════════════════════
#  N 维度：接近 52 周新高（零杯柄/零平台检测）
# ═══════════════════════════════════════════

def _fetch_chart_single(code: str) -> Tuple[str, dict]:
    """
    获取 250 日收盘价数组，计算 near_high_ratio + 25日动量。
    返回 (code, {near_high_ratio, gain_from_low, momentum...})。
    """
    ts = get_client()
    ts_code = _normalize_tscode(code)

    end = datetime.now()
    start = end - timedelta(days=380)

    try:
        df = ts.daily(ts_code=ts_code,
                       start_date=start.strftime("%Y%m%d"),
                       end_date=end.strftime("%Y%m%d"))
        if df is None or len(df) < RPS_WINDOW:
            # 数据不够 250 天时，N 维度(接近新高)给 0，但动量(只需26天)还能算
            near_high_ratio = 0
            gain_from_low = 0
            if df is not None and len(df) >= 25:
                close = df['close'].values.astype(float)[::-1]
                mom = _calc_25day_momentum(close)
            else:
                return code, {"near_high_ratio": 0, "gain_from_low": 0,
                              "momentum_annualized": 0, "momentum_r2": 0, "momentum_score": 0}
            return code, {
                "near_high_ratio": near_high_ratio,
                "gain_from_low": gain_from_low,
                "momentum_annualized": mom["annualized"],
                "momentum_r2": mom["r_squared"],
                "momentum_score": mom["score"],
            }

        # 翻转为正序（旧→新）
        close = df['close'].values.astype(float)[::-1]

        high_52w = float(np.max(close[-RPS_WINDOW:]))
        low_52w = float(np.min(close[-RPS_WINDOW:]))
        current = float(close[-1])
        near_high_ratio = current / high_52w if high_52w > 0 else 0
        gain_from_low = (current - low_52w) / low_52w if low_52w > 0 else 0

        # 25日动量
        mom = _calc_25day_momentum(close)

        return code, {
            "near_high_ratio": near_high_ratio,
            "gain_from_low": round(float(gain_from_low), 4),
            "momentum_annualized": mom["annualized"],
            "momentum_r2": mom["r_squared"],
            "momentum_score": mom["score"],
        }
    except Exception:
        return code, {"near_high_ratio": 0, "gain_from_low": 0,
                      "momentum_annualized": 0, "momentum_r2": 0, "momentum_score": 0}


def _batch_fetch_charts(codes: List[str]) -> Dict[str, dict]:
    """并发获取多只股票的 52 周新高比率（轻量版，无杯柄检测）"""
    result = {}
    total = len(codes)
    done = 0
    logger.info(f"获取 N 维度(接近新高): {total}只")

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_map = {executor.submit(_fetch_chart_single, code): code for code in codes}
        for future in concurrent.futures.as_completed(future_map):
            done += 1
            try:
                code, chart = future.result()
                result[code] = chart
            except Exception:
                pass
            if done % 200 == 0 or done == total:
                logger.info(f"  N维度进度: {done}/{total}")

    logger.info(f"N 维度完成: {len(result)}只")
    return result


# ═══════════════════════════════════════════
#  G 维度：板块强度排名
# ═══════════════════════════════════════════


def _calc_sector_rankings(trade_date: str) -> Dict:
    """
    计算 5/10/20 日板块涨幅排名，返回前6板块（去重）。
    新增调用：交易日历(1次) + daily(4次) ≈ 1-2秒
    """
    try:
        from app.tushare_client import get_client as _get_ts
        tc = _get_ts()

        # 获取交易日历，确定5/10/20个交易日前日期
        start = (datetime.strptime(trade_date, "%Y%m%d") - timedelta(days=35)).strftime("%Y%m%d")
        cal = tc.trade_cal(start_date=start, end_date=trade_date)
        if cal is None or cal.empty:
            return {"rankings": {}, "top_sectors": []}

        trading_days = cal[cal["is_open"] == 1].sort_values("cal_date", ascending=False)
        dates = {
            "d5":  trading_days.iloc[5]["cal_date"]  if len(trading_days) > 5  else trading_days.iloc[-1]["cal_date"],
            "d10": trading_days.iloc[10]["cal_date"] if len(trading_days) > 10 else trading_days.iloc[-1]["cal_date"],
            "d20": trading_days.iloc[20]["cal_date"] if len(trading_days) > 20 else trading_days.iloc[-1]["cal_date"],
        }

        # 获取全市场行情快照
        snapshots = {"now": trade_date, **dates}
        daily_data = {}
        for label, dt in snapshots.items():
            tc.wait_for_rate_limit()
            df = tc.pro.daily(trade_date=dt)
            if df is not None and not df.empty:
                daily_data[label] = df[["ts_code", "close"]].rename(columns={"close": f"close_{label}"})

        # 如果今天还没数据（盘前/盘中），用最近交易日替代"now"
        if "now" not in daily_data and len(trading_days) > 1:
            prev_date = trading_days.iloc[1]["cal_date"]
            tc.wait_for_rate_limit()
            df_prev = tc.pro.daily(trade_date=prev_date)
            if df_prev is not None and not df_prev.empty:
                daily_data["now"] = df_prev[["ts_code", "close"]].rename(columns={"close": "close_now"})

        if len(daily_data) < 4:
            return {"rankings": {}, "top_sectors": []}

        # 获取行业归属
        df_stock = tc.stock_basic()
        if df_stock is None or df_stock.empty:
            return {"rankings": {}, "top_sectors": []}
        industry_map = dict(zip(df_stock["ts_code"], df_stock["industry"]))

        # 合并数据
        merged = daily_data["now"]
        for label in ["d5", "d10", "d20"]:
            if label in daily_data:
                merged = merged.merge(daily_data[label], on="ts_code", how="inner")

        merged["industry"] = merged["ts_code"].map(industry_map)
        merged = merged.dropna(subset=["industry"])
        merged[merged["industry"] == ""] = "其他"

        # 计算各窗口涨幅、按行业分组
        rankings = {}
        top_set = set()
        all_rankings = {}
        for label, days in [("d5", "5日"), ("d10", "10日"), ("d20", "20日")]:
            if label not in daily_data:
                continue
            col_now = "close_now"
            col_ago = f"close_{label}"
            merged["ret"] = (merged[col_now].astype(float) - merged[col_ago].astype(float)) / merged[col_ago].astype(float)
            grouped = merged.groupby("industry")["ret"].mean().sort_values(ascending=False)
            all_rankings[days] = grouped
            top6 = [(ind, round(float(v) * 100, 2)) for ind, v in grouped.head(6).items()]
            rankings[days] = top6
            for ind, _ in top6:
                top_set.add(ind)

        # 综合排名：3个窗口排名求平均，取前30
        if len(all_rankings) >= 2:
            rank_sum = {}
            for days, grp in all_rankings.items():
                ranked = grp.rank(ascending=False)
                for ind, r in ranked.items():
                    rank_sum[ind] = rank_sum.get(ind, 0) + r
            avg_rank = sorted(rank_sum.items(), key=lambda x: x[1])
            top30 = [ind for ind, _ in avg_rank[:30]]
        else:
            top30 = list(top_set)

        return {
            "rankings": rankings,
            "top_sectors": list(top_set),
            "top30_sectors": top30,
        }
    except Exception as e:
        logger.warning(f"板块排名计算失败: {e}")
        return {"rankings": {}, "top_sectors": []}


# ═══════════════════════════════════════════
#  市场趋势
# ═══════════════════════════════════════════

def _check_market_trend() -> dict:
    """4指数 MA10 法判断市场状态"""
    indexes = {
        "大盘(沪深300)": "000300.SH",
        "小盘(中证1000)": "000852.SH",
        "创业板指": "399006.SZ",
        "上证指数": "000001.SH",
    }
    ts = get_client()
    above = 0
    details = []
    end = datetime.now().strftime("%Y%m%d")
    start = (datetime.now() - timedelta(days=60)).strftime("%Y%m%d")

    for name, code in indexes.items():
        try:
            df = ts.index_daily(ts_code=code,
                                start_date=start,
                                end_date=end)
            if df is None or len(df) < 15:
                logger.warning(f"{name}({code}) 数据不足，跳过")
                continue
            close = df["close"].values.astype(float)
            current = close[0]                # tushare 降序，最新在最前
            ma10 = np.mean(close[:10])
            is_above = current > ma10
            if is_above:
                above += 1
            details.append(f"{name}={current:.1f}/MA10={ma10:.1f} {'✅' if is_above else '❌'}")
        except Exception as e:
            logger.warning(f"{name}({code}) 获取失败: {e}")

    if above >= 3:
        state, ok = "正常", True
    elif above == 2:
        state, ok = "不明", False
    else:
        state, ok = "走弱", False

    tip = {
        "正常": f"4指数中{above}/4站上MA10，市场状态正常",
        "不明": "4指数中2/4站上MA10，方向不明，谨慎操作",
        "走弱": f"4指数中仅{above}/4站上MA10，市场走弱，注意风险",
    }[state]

    logger.info(f"市场趋势: {state}({above}/4)  {'|'.join(details)}")
    return {"ok": ok, "state": state, "count": above, "details": details, "tip": tip}


# ═══════════════════════════════════════════
#  25日动量（五福七星算法）
# ═══════════════════════════════════════════

def _calc_25day_momentum(close_prices):
    """
    25日动量（五福双翼算法，仅日线收盘价，不含盘中实时）
    输入: close_prices (numpy array, 至少25个)
    返回: {annualized, r_squared, score}
    """
    import math
    if close_prices is None or len(close_prices) < 25:
        return {"annualized": 0, "r_squared": 0, "score": 0}

    recent = close_prices[-25:]
    y = np.log(recent)
    x = np.arange(25)
    weights = np.linspace(1, 2, 25)
    W = weights ** 2  # 五福：权重平方

    # 手动加权最小二乘（WLS）
    W_sum = np.sum(W)
    x_bar = np.sum(W * x) / W_sum
    y_bar = np.sum(W * y) / W_sum
    dx = x - x_bar
    dy = y - y_bar
    variance_x = np.sum(W * dx ** 2)

    if variance_x == 0:
        return {"annualized": 0, "r_squared": 0, "score": 0}

    slope = np.sum(W * dx * dy) / variance_x
    intercept = y_bar - slope * x_bar
    annualized = math.exp(slope * 250) - 1

    # R²（五福：用 weights 不是 W）
    y_pred = slope * x + intercept
    ss_res = np.sum(weights * (y - y_pred) ** 2)
    ss_tot = np.sum(weights * (y - np.mean(y)) ** 2)
    r2 = 1 - ss_res / ss_tot if ss_tot != 0 else 0

    return {
        "annualized": round(float(annualized * 100), 2),
        "r_squared": round(float(r2), 4),
        "score": round(float(annualized * r2), 4),
    }


# ═══════════════════════════════════════════
#  八维度打分
# ═══════════════════════════════════════════

def _calc_score(code, name, circ_mv, turnover, rps, market_ok, fin, chart,
                industry: str = "", top_sectors: set = None,
                sector_rps: float = 50, sector_rank: int = 0, sector_count: int = 0) -> Tuple[int, dict]:
    """计算 8 维度得分（含 G 板块强度），返回 (score, details_dict)"""
    score = 0
    d = {}
    top_sectors = top_sectors or set()

    # ── C: 扣非净利润同比 ≥ 25% ──
    eps_growth = fin.get('np_cut_yoy')
    c_pass = bool(eps_growth is not None and eps_growth >= C_GROWTH_MIN)
    d['C'] = {
        "pass": c_pass,
        "value": f"{eps_growth:.2f}%" if eps_growth is not None else "暂无",
        "desc": "当季扣非净利润同比增速",
        "threshold": f"≥ {C_GROWTH_MIN}%",
        "detail": eps_growth,
    }
    if c_pass:
        score += 1

    # ── A亮灯: ROE ≥ 17% AND 3年CAGR ≥ 20% ──
    roe = fin.get('roe')
    avg_growth = fin.get('avg_growth_5yr')
    a_pass = bool(roe is not None and roe >= ROE_MIN and
                  avg_growth is not None and avg_growth >= AVG_GROWTH_MIN)
    d['A'] = {
        "pass": a_pass,
        "roe": f"{roe:.2f}%" if roe is not None else "暂无",
        "avg_growth_5yr": f"{avg_growth:.2f}%" if avg_growth is not None else "暂无",
        "desc": "ROE ≥ 17% 且 近3年净利润复合增速 ≥ 20%",
        "threshold": f"ROE≥{ROE_MIN}%, 3年CAGR≥{AVG_GROWTH_MIN}%",
        "detail_roe": roe,
        "detail_avg5": avg_growth,
    }
    if a_pass:
        score += 1

    # ── N: 接近 52 周新高 ──
    near_high_ratio = float(chart.get('near_high_ratio', 0))
    n_pass = bool(near_high_ratio >= NEAR_HIGH_THRESHOLD)
    gain_from_low = float(chart.get('gain_from_low', 0))
    d['N'] = {
        "pass": n_pass,
        "value": f"{near_high_ratio:.1%}",
        "desc": "接近新高" if n_pass else "远离高点",
        "near_high_ratio": round(near_high_ratio, 2),
        "gain_from_low": round(gain_from_low, 4),
        "threshold": f"距52周高 ≤ {1-NEAR_HIGH_THRESHOLD:.0%}",
    }
    if n_pass:
        score += 1

    # ── S: 流通市值 50~500 亿 ──
    s_pass = bool(MIN_MARKET_CAP <= circ_mv <= MAX_MARKET_CAP)
    d['S'] = {
        "pass": s_pass,
        "value": f"{circ_mv / 1e8:.1f}亿",
        "desc": "流通市值适中",
        "threshold": f"{MIN_MARKET_CAP / 1e8:.0f}亿 ~ {MAX_MARKET_CAP / 1e8:.0f}亿",
    }
    if s_pass:
        score += 1

    # ── L: 板块内RPS前20%龙头 ──
    l_pass = bool(sector_rps >= 80)  # 板块内前20%
    d['L'] = {
        "pass": l_pass,
        "value": round(float(sector_rps), 1),
        "global_rps": round(float(rps), 1),
        "desc": "板块内RPS前20%龙头（全量板块个股排名，前20%亮灯，前50%保留）",
        "threshold": "板块内前20%",
        "sector_rank": sector_rank,
        "sector_count": sector_count,
        "sector_name": industry,
    }
    if l_pass:
        score += 1

    # ── I: 25日动量（0～100区间亮灯，小0和大100都不亮） ──
    momentum_score = chart.get('momentum_score', 0)
    momentum_ann = chart.get('momentum_annualized', 0)
    momentum_r2 = chart.get('momentum_r2', 0)
    i_pass = bool(0 < momentum_score <= 100)
    d['I'] = {
        "pass": i_pass,
        "value": f"{momentum_score:.4f}",
        "desc": "25日动量（年化×R²，五福算法）",
        "threshold": "0 < 得分 ≤ 100",
        "momentum_annualized": momentum_ann,
        "momentum_r2": momentum_r2,
        "momentum_score": momentum_score,
    }
    if i_pass:
        score += 1

    # ── M: 4指数MA10法 ──
    m_ok = market_ok["ok"] if isinstance(market_ok, dict) else bool(market_ok)
    m_state = market_ok.get("state", "?") if isinstance(market_ok, dict) else ("正常" if market_ok else "走弱")
    m_count = market_ok.get("count", 0) if isinstance(market_ok, dict) else 0
    if m_ok:
        score += 1
    d['M'] = {
        "pass": m_ok,
        "value": f"{'✅' if m_ok else '❌'} {m_state} ({m_count}/4)",
        "desc": f"4指数MA10法: {m_state}",
    }

    # ── G: 行业板块强度 ──
    g_pass = bool(industry in top_sectors)
    if g_pass:
        score += 1
    d['G'] = {
        "pass": g_pass,
        "value": f"⚡板块走强" if g_pass else "板块一般",
        "desc": "所属行业在5/10/20日板块涨幅前6",
        "industry": industry,
    }

    return score, d


# ═══════════════════════════════════════════
#  主函数
# ═══════════════════════════════════════════

def _is_after_market_close() -> bool:
    """
    判断是否过了 A 股收盘时间（15:00）。
    周末/节假日也返回 False（不开市就不算"收盘后"）。
    """
    now = datetime.now()
    if now.weekday() >= 5:  # 周六日
        return False
    # 15:00 之后算收盘
    return now.hour >= 15


def _market_today_str() -> str:
    """返回"市场今天"的日期：交易日下午15点后=今天，其他=最近交易日"""
    from app.tushare_client import get_client as _get_ts
    try:
        if _is_after_market_close():
            return datetime.now().strftime("%Y%m%d")
        return _get_ts().latest_trade_date()
    except Exception:
        return datetime.now().strftime("%Y%m%d")


def canslim_screen(force_refresh: bool = False, date: str = None) -> dict:
    """
    CANSLIM 全市场扫描，返回 ≥5 分全部结果。

    缓存策略（按日期，一天只算一次，感知交易时段）:
      - 交易时段(9:30-15:00) → 不触发扫描，显示最近缓存
      - 收盘后(15:00后) → 允许扫描，一天只算一次
      - 周末/节假日 → 显示最近一个交易日的缓存
      - force_refresh → 强制计算（任何时候）
    """
    today_str = _market_today_str()
    target_date = date or today_str
    cache_file = _cache_file_for(target_date)
    logger.info(f"DEBUG1: target_date={target_date}, date={date}, force={force_refresh}, cache_file={cache_file}, exists={cache_file.exists()}")

    # ── 指定了非今天（市场今天）日期 → 读指定日期的缓存 ──
    if date and date != today_str:
        if cache_file.exists():
            with open(cache_file, "r", encoding="utf-8") as f:
                cached = json.load(f)
            logger.info(f"CANSLIM 缓存命中（{target_date}）")
            return cached
        return {"stocks": [], "meta": {"error": f"{target_date} 无缓存数据"}}

    # ── 有缓存 + 不强制 → 直接返回（一天只算一次） ──
    if cache_file.exists() and not force_refresh:
        logger.info(f"CANSLIM 缓存命中（{target_date}），直接返回")
        with open(cache_file, "r", encoding="utf-8") as f:
            cached = json.load(f)
        # debug: log cache meta
        dbg = cached.get("meta", {})
        logger.info(f"DEBUG canslim_screen: path={cache_file}, exists={cache_file.exists()}, total_high_score={dbg.get('total_high_score')}, stocks={len(cached.get('stocks',[]))}, stocks_all={len(cached.get('stocks_all',[]))}")
        return cached

    # ── 强制刷新 → 启动后台异步计算，立即返回状态 ──
    if force_refresh:
        logger.info("force_refresh=True，启动后台异步计算...")
        status = start_background_compute(today_str)
        return {
            "stocks": [],
            "meta": {
                "status": status["status"],
                "message": status["message"],
                "progress": status.get("progress", {}),
                "total_screened": 0,
                "elapsed": 0,
                "cached_at": "",
            },
        }

    # ── 没缓存 + 不强制 → 找最近 3 天的可用缓存 ──
    for i in range(1, 4):
        prev_date = (datetime.now() - timedelta(days=i)).strftime("%Y%m%d")
        prev_file = _cache_file_for(prev_date)
        if prev_file.exists():
            try:
                with open(prev_file, "r", encoding="utf-8") as f:
                    prev_data = json.load(f)
                if prev_data.get("stocks"):
                    logger.info(f"返回最近缓存: {prev_date}")
                    prev_data["meta"]["cached_at"] = f"📅 来自 {prev_date} 缓存"
                    prev_data["meta"]["note"] = "当前无最新缓存，显示最近一次结果"
                    return prev_data
            except Exception:
                continue

    # ── 完全没有缓存 → 触发计算（首次运行） ──
    logger.info("无任何可用缓存，首次运行 CANSLIM 扫描...")
    return _compute_canslim(today_str)


# ═══════════════════════════════════════════════
#  计算主逻辑
# ═══════════════════════════════════════════════

def _compute_canslim(date_str: str) -> dict:
    """
    优化管道：
    Step1: 行情获取 + 清洗（含股价<5/上市<1年）
    Step2: 流通市值提前过滤 → RPS计算（同层级排名）
    Step3: 快速分预筛（S/I/M/N_near_high） → 跳过低概率股的财务
    Step4: 财务获取（合并fina_indicator）+ ROE/增速门控
    Step5: K线形态（RPS缓存共享，无额外API）
    Step6: M维度 + 全面打分
    """
    _update_progress("start", 0, "开始 CANSLIM 全市场扫描（优化管道）...")
    logger.info("=== CANSLIM 全市场扫描开始（优化管道）===")
    t0 = time.time()

    # ═══════════════════════════════════════════
    #  Step 1: 行情 + 多级便宜过滤
    # ═══════════════════════════════════════════
    _update_progress("fetch_spot", 5, "获取全市场实时行情数据...")
    df_spot = _fetch_market_data()
    if df_spot is None or df_spot.empty:
        return {"stocks": [], "meta": {"error": "行情数据获取失败"}}
    _update_progress("filter", 10, f"行情 {len(df_spot)} 只，过滤中...")

    filter_stats: dict = {}  # 记录每步过滤数量

    # 1a) 基础过滤：ST/退市/停牌/科创板/创业板
    df_spot = _filter_dataframe(df_spot)
    filter_stats["基础过滤"] = len(df_spot)
    logger.info(f"基础过滤后: {len(df_spot)}只")

    # 1b) 股价 < 5元 排除（CANSLIM 极少标的小于5元）
    df_spot = df_spot[df_spot['最新价'] >= 5]
    filter_stats["股价≥5元"] = len(df_spot)
    logger.info(f"股价>=5元过滤后: {len(df_spot)}只")

    # 1c) 上市 < 1年 排除（不够250日算RPS）
    one_year_ago = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")
    if '上市日期' in df_spot.columns:
        df_spot = df_spot[df_spot['上市日期'] <= one_year_ago]
        filter_stats["上市≥1年"] = len(df_spot)
        logger.info(f"上市>=1年过滤后: {len(df_spot)}只")

    # 1d) 成交额 < 4亿 排除（流动性不足）
    if '成交额' in df_spot.columns:
        before = len(df_spot)
        df_spot = df_spot[df_spot['成交额'] >= 40000]  # 4亿（成交额单位:万元）
        filter_stats["成交额≥4亿"] = len(df_spot)
        logger.info(f"成交额>=4亿过滤后: {len(df_spot)}只 (剔除{before - len(df_spot)}只)")

    total_raw = len(df_spot)
    if total_raw == 0:
        _update_progress("done", 100, "无股票通过过滤")
        return {"stocks": [], "meta": {"total": 0, "elapsed": 0}}

    # ═══════════════════════════════════════════
    #  Step 2: 流通市值提前过滤 → RPS（同层级）
    # ═══════════════════════════════════════════
    df_candidates = df_spot[
        (df_spot['流通市值'] >= FILTER_MIN_MARKET_CAP) &
        (df_spot['流通市值'] <= FILTER_MAX_MARKET_CAP)
    ].copy()
    total_pre = len(df_candidates)
    filter_stats["市值50亿~3000亿"] = total_pre
    logger.info(f"流通市值过滤后入围: {total_pre}只")
    _update_progress("filter", 20, f"市值过滤后 {total_pre} 只")

    if total_pre == 0:
        return {"stocks": [], "meta": {"total": 0, "elapsed": round(time.time() - t0, 1)}}

    # RPS 计算（2次API全市场快照）
    candidate_codes = df_candidates['代码'].tolist()
    _update_progress("rps", 25, f"批量RPS（2次API全市场快照）...")
    ret_map = _batch_calc_rps_fast(candidate_codes)
    if ret_map:
        values = np.array(list(ret_map.values()))
        if len(values) > 1:
            ranks = np.argsort(np.argsort(values))
            rps_map = {}
            for idx, code in enumerate(ret_map.keys()):
                pct = ranks[idx] / max(len(values) - 1, 1) * 100
                rps_map[code] = round(pct, 1)
        else:
            rps_map = {code: 50.0 for code in ret_map}
    else:
        rps_map = {}
    _update_progress("rps", 35, f"RPS 完成，有效 {len(rps_map)} 只")

    # ── 全市场行业映射 + 板块内RPS百分位（L维度用，基于全量个股） ──
    full_industry_map = {}
    try:
        tc = get_client()
        df_stock = tc.stock_basic()
        if df_stock is not None and not df_stock.empty:
            for _, row in df_stock.iterrows():
                code = _strip_tscode(row["ts_code"])
                ind = str(row.get("industry", ""))
                if ind and ind != "nan" and ind != "":
                    full_industry_map[code] = ind
    except Exception as e:
        logger.warning(f"全量行业映射获取失败: {e}")

    # 构建板块→全量股票映射（基于全市场 rps_map）
    sector_stocks = {}
    for code in rps_map:
        ind = full_industry_map.get(code)
        if ind:
            sector_stocks.setdefault(ind, []).append(code)

    # 计算每只股票在板块内的RPS百分位（0~1，越小排名越靠前）
    sector_rps_pct = {}
    sector_rank_info = {}
    for sector, codes in sector_stocks.items():
        sorted_codes = sorted(codes, key=lambda c: rps_map.get(c, 0), reverse=True)
        n = len(sorted_codes)
        for rank, c in enumerate(sorted_codes):
            pct = (rank + 1) / n
            sector_rps_pct[c] = pct
            sector_rank_info[c] = (rank + 1, n)
    _update_progress("rps", 38, f"板块内RPS排名完成: {len(sector_stocks)}个板块")

    # ═══════════════════════════════════════════
    #  Step 3: G 板块前30过滤（IBD：先锁定强势板块，再找龙头）
    # ═══════════════════════════════════════════
    _update_progress("sectors", 37, "计算板块强度排名...")
    sector_data = _calc_sector_rankings(date_str)
    top_sectors = set(sector_data.get("top_sectors", []))      # 前6板块（G维度亮灯用）
    top30_sectors = set(sector_data.get("top30_sectors", []))  # 前30板块（过滤用）
    sector_before = len(df_candidates)
    if top30_sectors and '行业' in df_candidates.columns:
        df_candidates = df_candidates[df_candidates['行业'].isin(top30_sectors)]
        candidate_codes = df_candidates['代码'].tolist()
        total_pre = len(df_candidates)
        filter_stats["板块前30"] = total_pre
        logger.info(f"板块排名前30过滤: {sector_before}→{total_pre}只")
    _update_progress("sectors", 40, f"板块前30过滤后 {len(df_candidates)} 只")

    # ── L: 板块内RPS去后50%（基于全量个股排名，在财务门控前面） ──
    before_l = len(df_candidates)
    df_candidates = df_candidates[df_candidates['代码'].map(
        lambda c: sector_rps_pct.get(c, 0) <= 0.5)]
    removed_l = before_l - len(df_candidates)
    candidate_codes = df_candidates['代码'].tolist()
    total_pre = len(df_candidates)
    filter_stats["L板块内前50%"] = total_pre
    logger.info(f"L板块内去后50%: 去掉{removed_l}只，剩余{total_pre}只")
    _update_progress("rps", 43, f"L去后50%后 {len(df_candidates)} 只")
    if len(df_candidates) == 0:
        return {"stocks": [], "meta": {"total": 0, "elapsed": round(time.time() - t0, 1)}}

    # ═══════════════════════════════════════════
    #  Step 4: 财务数据 + ROE/增速门控
    # ═══════════════════════════════════════════
    pre_filtered = candidate_codes
    _update_progress("financial", 45, f"获取 {len(pre_filtered)} 只财务数据...")
    fin_cache_raw = _batch_fetch_financial(pre_filtered)
    _update_progress("financial", 60, f"财务完成，{len(fin_cache_raw)} 只")

    # ROE/增速门控：ROE<0% 或 扣非同比<0% 或 CAGR<0% → 直接剔除
    fin_cache = {}
    removed_codes = set()
    for code, fin in fin_cache_raw.items():
        roe = fin.get('roe')
        eps = fin.get('np_cut_yoy')
        cagr = fin.get('avg_growth_5yr')
        if (roe is not None and roe < 0) or (eps is not None and eps < 0) or (cagr is not None and cagr < 0):
            removed_codes.add(code)
            continue
        fin_cache[code] = fin
    if removed_codes:
        df_candidates = df_candidates[~df_candidates['代码'].isin(removed_codes)]
        total_pre = len(df_candidates)
        candidate_codes = df_candidates['代码'].tolist()
    filter_stats["财务门控后"] = total_pre
    logger.info(f"财务门控剔除: {len(removed_codes)}只")

    # C/A 门控：C（扣非同比≥25%）或 A（ROE≥17%+3年CAGR≥20%）或 A宽松（ROE>10%+CAGR>10%）至少一个通过
    ca_removed = set()
    for code, fin in fin_cache.items():
        eps = fin.get('np_cut_yoy')
        roe = fin.get('roe')
        avg_growth = fin.get('avg_growth_5yr')
        c_pass = (eps is not None and eps >= C_GROWTH_MIN)
        a_pass = (roe is not None and roe >= ROE_MIN and
                  avg_growth is not None and avg_growth >= AVG_GROWTH_MIN)
        a_loose = (eps is not None and eps > 15 and
                   roe is not None and roe > 10 and
                   avg_growth is not None and avg_growth > 10)
        if not c_pass and not a_pass and not a_loose:
            ca_removed.add(code)
    # 同时剔除财务数据缺失的（不在 fin_cache 中，取数失败）
    all_candidate_set = set(df_candidates['代码'].tolist())
    fin_cached_set = set(fin_cache.keys())
    missing_fin = all_candidate_set - fin_cached_set
    if missing_fin:
        ca_removed.update(missing_fin)
        logger.info(f"财务数据缺失剔除: {len(missing_fin)}只")
    if ca_removed:
        fin_cache = {k: v for k, v in fin_cache.items() if k not in ca_removed}
        df_candidates = df_candidates[~df_candidates['代码'].isin(ca_removed)]
        total_pre = len(df_candidates)
        candidate_codes = df_candidates['代码'].tolist()
    filter_stats["C/A至少一并通过"] = total_pre
    logger.info(f"C/A门控(C≥{C_GROWTH_MIN}%或A≥{ROE_MIN}%+3年CAGR≥{AVG_GROWTH_MIN}%或A宽松ROE>10%+CAGR>10%)剔除: {len(ca_removed)}只（含{len(missing_fin)}只无财务数据），剩余{total_pre}只")

    # ═══════════════════════════════════════════
    #  Step 5: K 线形态（由 RPS 内存缓存共享，不额外请求）
    # ═══════════════════════════════════════════
    _update_progress("chart", 65, f"分析 {len(candidate_codes)} 只 K 线形态...")
    chart_cache = _batch_fetch_charts(candidate_codes)
    _update_progress("chart", 75, f"形态完成，{len(chart_cache)} 只")

    # ═══════════════════════════════════════════
    #  Step 6: 板块内RPS排名（L维度用，基于全量个股数据）
    # ═══════════════════════════════════════════
    _update_progress("sector_rps", 78, "计算板块内RPS排名...")
    # 直接复用前面算好的 sector_rps_pct + sector_rank_info（全量数据）
    sector_rps_map: dict[str, tuple] = {}
    for code in candidate_codes:
        pct = sector_rps_pct.get(code, 0.5)
        rank, total = sector_rank_info.get(code, (0, 0))
        sector_rps_map[code] = (
            round((1 - pct) * 100, 1),  # 转成0~100分，越高越好
            rank,
            total
        )

    # ═══════════════════════════════════════════
    #  Step 7: M 维度 + 全面打分
    # ═══════════════════════════════════════════
    _update_progress("market", 80, "判断市场大势...")
    market_trend = _check_market_trend()
    market_ok = market_trend["ok"]

    _update_progress("scoring", 85, f"打分 {total_pre} 只...")
    scored = []
    for _, row in df_candidates.iterrows():
        code = row['代码']
        name = row['名称']
        circ_mv = float(row['流通市值'])
        turnover = float(row.get('换手率', 0)) / 100.0
        fin = fin_cache.get(code, {})
        rps = rps_map.get(code, 0)
        chart = chart_cache.get(code, {})
        industry = row.get('行业', '')
        score_val, details = _calc_score(code, name, circ_mv, turnover, rps, market_ok, fin, chart,
                                         industry=industry, top_sectors=top_sectors,
                                         sector_rps=sector_rps_map.get(code, (50, 0, 0))[0],
                                         sector_rank=sector_rps_map.get(code, (50, 0, 0))[1],
                                         sector_count=sector_rps_map.get(code, (50, 0, 0))[2])
        details['流通市值'] = f"{circ_mv / 1e8:.1f}亿"
        details['换手率'] = f"{turnover * 100:.2f}%"
        details['RPS'] = rps
        scored.append({
                "code": code, "name": name, "score": score_val,
                "industry": industry,
                "price": float(row.get('最新价', 0) or 0),
                "change_pct": float(row.get('涨跌幅', 0) or 0),
                "details": details,
            })

    scored.sort(key=lambda x: (-x['score'], -x['details'].get('RPS', 0)))
    elapsed = round(time.time() - t0, 1)

    # 只保留 ≥5 分的结果（前端有分页，不再限制条数）
    high_score_stocks = [s for s in scored if s["score"] >= 5]

    result = {
        "stocks": high_score_stocks,
        "stocks_all": scored,
        "meta": {
            "total_screened": len([s for s in scored if s["score"] >= 3]),
            "total_high_score": len(high_score_stocks),
            "total_all": total_raw,
            "total_rps_base": len(rps_map),
            "filter_stats": filter_stats,
            "elapsed": elapsed,
            "cached_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "rps_window": f"IBD三窗口(250d×63%+125d×21%+50d×16%)",
            "data_source": "tushare",
            "market_cap_range": f"{FILTER_MIN_MARKET_CAP / 1e8:.0f}亿 ~ {FILTER_MAX_MARKET_CAP / 1e8:.0f}亿（筛选） S: {MIN_MARKET_CAP / 1e8:.0f}亿 ~ {MAX_MARKET_CAP / 1e8:.0f}亿（亮灯）",
            "momentum_threshold": f"I: 动量≥{I_MOMENTUM_THRESHOLD}",
            "market_ok": market_trend["ok"],
            "market_state": market_trend["state"],
            "market_count": market_trend["count"],
            "market_tip": market_trend["tip"],
            "sector_rankings": sector_data.get("rankings", {}),
            "data_completeness": {
                "rps": f"{len(rps_map)}/{total_pre} ({len(rps_map)/max(total_pre,1)*100:.0f}%)",
                "financial": f"{len(fin_cache)}/{len(pre_filtered)} ({len(fin_cache)/max(len(pre_filtered),1)*100:.0f}%)",
                "chart": f"{len(chart_cache)}/{total_pre} ({len(chart_cache)/max(total_pre,1)*100:.0f}%)",
                "prescreen_pct": "-",
            },
        },
        "cached_at": time.time(),
    }

    # 写入缓存
    cache_file = _cache_file_for(date_str)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=str)
    from app.cache import cleanup_expired
    cleanup_expired(ttl_overrides={"canslim_": 86400 * 3})

    logger.info(f"CANSLIM 完成: {len(high_score_stocks)}只通过(≥5分), 耗时{elapsed}s")
    _update_progress("done", 100, f"扫描完成！{len(scored)}只通过筛选，耗时{elapsed}秒")
    return result


# ── 降级: 腾讯财经（最后兜底） ──────────────

def _fetch_from_tencent() -> Optional[pd.DataFrame]:
    """从腾讯财经 API 获取全市场行情。"""
    import httpx as _httpx
    import akshare as ak

    try:
        df_codes = ak.stock_info_a_code_name()
        codes = df_codes["code"].tolist()
    except Exception:
        codes = []
        for prefix in ["600", "601", "603", "605", "000", "001", "002", "003"]:
            codes.extend([f"{prefix}{i:03d}" for i in range(1, 999)])

    logger.info(f"腾讯财经: 获取 {len(codes)} 只股票行情")
    _update_progress("fetch_spot", 8, f"腾讯财经 {len(codes)} 只（分批发）...")

    batch_size = 50
    rows = []
    for start in range(0, len(codes), batch_size):
        batch = codes[start:start + batch_size]
        symbols = ",".join(f"sh{c}" if c.startswith(("6", "9")) else f"sz{c}" for c in batch)
        url = f"http://qt.gtimg.cn/q={symbols}"
        for attempt in range(3):
            try:
                r = _httpx.get(url, timeout=15)
                if r.status_code != 200:
                    continue
                for line in r.text.strip().split("\n"):
                    line = line.strip().rstrip(";")
                    if "=" not in line:
                        continue
                    parts = line.split("=", 1)
                    if len(parts) != 2:
                        continue
                    val = parts[1].strip('"').split("~")
                    if len(val) < 10:
                        continue
                    try:
                        current_price = float(val[3]) if val[3] else 0
                        prev_close = float(val[4]) if val[4] else 0
                        volume = int(val[6]) if val[6] else 0
                        change_pct = round((current_price - prev_close) / prev_close * 100, 2) if prev_close > 0 else 0
                        name = val[1]
                        code = val[2]
                        turnover = volume * 100 * current_price / max(100e8, 1) * 100
                        rows.append({
                            "代码": code, "名称": name, "最新价": current_price,
                            "涨跌幅": change_pct, "流通市值": 100e8,
                            "换手率": turnover, "成交量": volume * 100,
                        })
                    except (ValueError, IndexError):
                        continue
                break
            except Exception:
                if attempt < 2:
                    time.sleep(1)

    if not rows:
        raise ConnectionError("腾讯财经未返回数据")

    return pd.DataFrame(rows)
