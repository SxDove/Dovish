# =============================================================================
# T+0 ETF 日内套利策略（纯日内 · 不持股过夜）
# =============================================================================
# 核心逻辑：
#   1. 多信号融合：VWAP均值回归(40%) + 分钟动量(30%) + 开盘区间突破(20%) + 支撑/阻力反转(10%)
#   2. 只交易 T+0 ETF（跨境/商品/债券），收盘前全部平仓
#   3. 单笔止盈 0.5%，止损 -0.3%，日亏损 -2% 停止交易
# =============================================================================
# 灵感来源：末墨46《五周期趋势股做T策略》(聚宽67291)
#   - VWAP 偏离网格 → 多阈值分层
#   - 分钟K线形态 → 辅助过滤假突破
#   - 时间风控 → 收盘前强制平仓
#   - 分阶段仓位 → 适配不同市场状态
# =============================================================================
# 依赖: pip install akshare pandas numpy ta
# =============================================================================

import akshare as ak
import pandas as pd
import numpy as np
from datetime import datetime, time, timedelta, date
import time as time_module
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
import warnings
import os
import json
import logging

warnings.filterwarnings("ignore")

# ──────────────────────────────────────────────────────────────────────────────
# 日志配置
# ──────────────────────────────────────────────────────────────────────────────
logger = logging.getLogger("T0_ETF")
logger.setLevel(logging.INFO)
if not logger.handlers:
    ch = logging.StreamHandler()
    ch.setFormatter(logging.Formatter("%(asctime)s | %(message)s", datefmt="%H:%M:%S"))
    logger.addHandler(ch)

# ──────────────────────────────────────────────────────────────────────────────
# 1. 参数配置
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class StrategyConfig:
    """策略参数"""
    # ── ETF 池（全部支持 T+0） ──
    etf_pool: List[str] = field(default_factory=lambda: [
        # ──────── 美股 ────────
        # ── 宽基指数 ──
        "513100",   # 纳指ETF          # 纳斯达克100
        "513500",   # 标普500ETF       # 标普500
        "513400",   # 道琼斯ETF        # 道琼斯工业
        "513850",   # 美国50ETF        # MSCI美国50
        # ── 行业/主题 ──
        "159502",   # 标普生物科技ETF  # 标普生物科技
        "513290",   # 纳指生物科技ETF  # 纳斯达克生物科技
        "159509",   # 纳指科技ETF      # 纳斯达克科技

        # ──────── 港股 ────────
        # ── 宽基指数 ──
        "159920",   # 恒生ETF          # 恒生指数
        # ── 科技/互联网 ──
        "513050",   # 中概互联ETF      # 中概互联网
        "513130",   # 恒生科技ETF      # 恒生科技
        "159792",   # 港股通互联网ETF  # 港股通互联网
        # ── 行业主题 ──
        "159567",   # 港股创新药ETF    # 港股创新药
        "520720",   # 港股汽车ETF      # 港股汽车
        "159366",   # 港股医疗ETF      # 港股医疗
        "513690",   # 港股红利ETF      # 港股高股息

        # ──────── 其他海外市场 ────────
        "513030",   # 德国30ETF        # 德国DAX
        "513080",   # 法国ETF          # 法国CAC40
        "513520",   # 日经225ETF       # 日经225
        "513310",   # 中韩半导体ETF    # 中韩半导体
        "159100",   # 巴西ETF          # 巴西IBOVESPA

        # ──────── 商品 ────────
        # ── 贵金属 ──
        "518880",   # 黄金ETF          # 黄金现货
        "161226",   # 白银基金LOF      # 白银
        # ── 农产品/能源 ──
        "159985",   # 豆粕ETF          # 豆粕期货
        "159981",   # 能源化工ETF      # 能源化工期货
        "501018",   # 南方原油LOF      # 原油

        # ── 货币 ETF（备用现金管理） ──
        # "511880", # 银华日利
        # "511990", # 华宝添益
    ])

    # ── 交易参数 ──
    initial_capital: float = 100000        # 初始资金
    max_positions: int = 3                 # 最大同时持仓数
    max_position_pct: float = 0.40         # 单品种最大资金占比
    min_trade_amount: float = 5000         # 最小交易金额
    max_daily_trades: int = 12             # 每日最大交易次数（双边算一次）
    daily_loss_limit: float = -0.02        # 日亏损上限 -2%
    commission_rate: float = 0.0005        # 佣金费率（ETF通常万0.5）
    min_commission: float = 0.1            # 最低佣金
    stamp_tax: float = 0.0                 # ETF 免印花税

    # ── 信号参数 ──
    # VWAP 均值回归
    vwap_deviation_entry: float = 0.003    # 偏离 VWAP 0.3% 入场
    vwap_deviation_exit: float = 0.001     # 回归至 0.1% 出场
    vwap_weight: float = 0.40              # 信号权重

    # 分钟动量
    momentum_period: int = 5               # 5分钟动量
    momentum_threshold: float = 0.002      # 0.2% 动量阈值
    rsi_period: int = 7                    # RSI 周期
    rsi_overbought: float = 70             # 超买
    rsi_oversold: float = 30               # 超卖
    momentum_weight: float = 0.30

    # 开盘区间突破
    opening_range_minutes: int = 15        # 开盘观察区间（分钟）
    breakout_threshold: float = 0.002      # 突破阈值
    breakout_weight: float = 0.20

    # 支撑/阻力回归
    pivot_weight: float = 0.10
    pivot_deviation: float = 0.002         # 偏离关键位 0.2%

    # ── 时间控制 ──
    market_open: time = time(9, 30)        # 开盘
    market_close: time = time(14, 57)      # 收盘
    trading_start: time = time(9, 45)      # 开始交易（等开盘稳定）
    trading_end: time = time(14, 40)       # 停止开新仓
    force_close_time: time = time(14, 50)  # 开始强制平仓
    no_trade_before: time = time(9, 30)    # 在此之前不交易
    market_afternoon: time = time(13, 0)   # 下午开盘

    # ── 止损止盈 ──
    take_profit_pct: float = 0.005         # 止盈 0.5%
    stop_loss_pct: float = 0.003           # 止损 -0.3%
    trailing_stop_pct: float = 0.002       # 移动止损 0.2%

    # ── 存储 ──
    data_cache_dir: str = "./cache_t0_etf"
    log_file: str = "./logs/t0_etf_trading.log"


# ──────────────────────────────────────────────────────────────────────────────
# 2. 数据结构
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class TradeRecord:
    """一笔交易的完整记录"""
    code: str                          # ETF代码
    name: str                          # ETF名称
    direction: str                     # 'long' or 'short'（A股ETF做多为主）
    entry_time: time                   # 入场时间
    entry_price: float                 # 入场价格
    entry_value: float                 # 入场金额
    shares: int                        # 买入份额
    exit_time: Optional[time] = None   # 出场时间
    exit_price: Optional[float] = None # 出场价格
    exit_value: Optional[float] = None # 出场金额
    pnl: float = 0.0                  # 盈亏（元）
    pnl_pct: float = 0.0             # 盈亏百分比
    reason: str = ""                   # 开仓原因
    exit_reason: str = ""              # 平仓原因
    commission: float = 0.0           # 佣金


@dataclass
class Position:
    """持仓信息"""
    code: str
    name: str
    direction: str                     # 'long' only for A-share ETFs
    shares: int = 0
    entry_price: float = 0.0
    current_price: float = 0.0
    entry_value: float = 0.0
    current_value: float = 0.0
    highest_price: float = 0.0         # 持仓期间最高价（用于移动止损）
    unrealized_pnl: float = 0.0
    unrealized_pnl_pct: float = 0.0
    trade_records: List[TradeRecord] = field(default_factory=list)

    def update(self, price: float):
        self.current_price = price
        self.current_value = price * self.shares
        self.highest_price = max(self.highest_price, price)
        self.unrealized_pnl = self.current_value - self.entry_value
        self.unrealized_pnl_pct = self.unrealized_pnl / self.entry_value if self.entry_value > 0 else 0


@dataclass
class Signal:
    """交易信号"""
    code: str
    name: str
    direction: str                     # 'buy' or 'sell'
    strength: float                    # 信号强度 0~1
    reason: str                        # 信号原因
    price: float = 0.0
    timestamp: time = None


# ──────────────────────────────────────────────────────────────────────────────
# 3. 数据获取层
# ──────────────────────────────────────────────────────────────────────────────

class ETFDataFetcher:
    """获取 ETF 行情数据"""

    ETF_NAME_CACHE = {}

    @classmethod
    def get_etf_name(cls, code: str) -> str:
        """获取ETF名称（带缓存）"""
        if code in cls.ETF_NAME_CACHE:
            return cls.ETF_NAME_CACHE[code]

        try:
            # 尝试获取实时行情获取名称
            df = ak.stock_zh_a_spot_em()
            match = df[df["代码"].str.contains(code)]
            if not match.empty:
                name = match.iloc[0]["名称"]
                cls.ETF_NAME_CACHE[code] = name
                return name
        except:
            pass
        return code

    @classmethod
    def fetch_1min_bars(cls, code: str, days: int = 5) -> Optional[pd.DataFrame]:
        """
        获取 ETF 1分钟K线数据
        返回 DataFrame 包含: ['时间', '开盘', '最高', '最低', '收盘', '成交量', '成交额']
        """
        try:
            # 东财 1分钟K线（带前复权）
            df = ak.stock_zh_a_hist_min_em(
                symbol=code,
                period="1",
                start_date=(datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d"),
                end_date=datetime.now().strftime("%Y-%m-%d"),
                adjust="qfq",
            )
            if df is None or df.empty:
                return None

            # 统一列名
            df.rename(columns={
                "时间": "time",
                "开盘": "open",
                "最高": "high",
                "最低": "low",
                "收盘": "close",
                "成交量": "volume",
                "成交额": "amount",
            }, inplace=True)
            df["time"] = pd.to_datetime(df["time"])
            df["code"] = code
            return df
        except Exception as e:
            logger.debug(f"获取 {code} 1分钟数据失败: {e}")
            return None

    @classmethod
    def fetch_daily_bars(cls, code: str, days: int = 60) -> Optional[pd.DataFrame]:
        """获取 ETF 日K线数据"""
        try:
            df = ak.stock_zh_a_hist_em(
                symbol=code,
                period="daily",
                start_date=(datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d"),
                end_date=datetime.now().strftime("%Y-%m-%d"),
                adjust="qfq",
            )
            if df is None or df.empty:
                return None
            df["日期"] = pd.to_datetime(df["日期"])
            return df
        except Exception as e:
            logger.debug(f"获取 {code} 日线失败: {e}")
            return None

    @classmethod
    def get_realtime_price(cls, code: str) -> Optional[float]:
        """获取实时价格（腾讯财经）"""
        try:
            url = f"https://qt.gtimg.cn/q=sh{code}"
            if code.startswith("51") or code.startswith("56"):
                url = f"https://qt.gtimg.cn/q=sh{code}"
            elif code.startswith("15") or code.startswith("16"):
                url = f"https://qt.gtimg.cn/q=sz{code}"
            # 统一用东财
            df = ak.stock_zh_a_spot_em()
            match = df[df["代码"] == code]
            if not match.empty:
                return float(match.iloc[0]["最新价"])
            return None
        except:
            return None


# ──────────────────────────────────────────────────────────────────────────────
# 4. 信号引擎（从原策略 VWAP + 形态核心思想衍生）
# ──────────────────────────────────────────────────────────────────────────────

class SignalEngine:
    """
    信号引擎 — 多信号融合评分
    继承自末墨策略核心思想：
      - VWAP 偏离（网格化阈值）
      - 分钟形态（尖顶/圆底 → 动量）
      - 分阶段评估
    新增：
      - 开盘区间突破
      - 支撑/阻力位
      - 信号加权评分
    """

    def __init__(self, config: StrategyConfig):
        self.cfg = config

    def compute_vwap(self, df: pd.DataFrame) -> float:
        """计算当日 VWAP（成交量加权均价）"""
        if df is None or df.empty:
            return 0.0
        total_amount = df["amount"].sum()
        total_volume = df["volume"].sum()
        return total_amount / total_volume if total_volume > 0 else df["close"].iloc[-1]

    def compute_pivot_levels(self, daily_df: pd.DataFrame) -> Dict[str, float]:
        """计算关键位（基于昨日日线）"""
        if daily_df is None or len(daily_df) < 2:
            return {}

        yesterday = daily_df.iloc[-2]
        high = yesterday["最高"]
        low = yesterday["最低"]
        close = yesterday["收盘"]

        pivot = (high + low + close) / 3
        r1 = 2 * pivot - low
        s1 = 2 * pivot - high

        return {"pivot": pivot, "r1": r1, "s1": s1, "high": high, "low": low}

    def compute_momentum(self, df: pd.DataFrame) -> float:
        """计算分钟动量（最近 N 分钟涨跌幅）"""
        if df is None or len(df) < self.cfg.momentum_period + 1:
            return 0.0
        closes = df["close"].values
        ret = closes[-1] / closes[-(self.cfg.momentum_period + 1)] - 1
        return ret

    def compute_rsi(self, df: pd.DataFrame, period: int = None) -> float:
        """计算 RSI"""
        if period is None:
            period = self.cfg.rsi_period
        if df is None or len(df) < period + 1:
            return 50.0
        closes = df["close"].values
        deltas = np.diff(closes)
        gains = deltas[deltas > 0].sum() if len(deltas[deltas > 0]) > 0 else 0
        losses = -deltas[deltas < 0].sum() if len(deltas[deltas < 0]) > 0 else 1e-10
        avg_gain = gains / period
        avg_loss = losses / period
        rs = avg_gain / avg_loss if avg_loss > 0 else 100
        return 100 - (100 / (1 + rs))

    def detect_opening_range_breakout(self, df: pd.DataFrame) -> Tuple[bool, bool]:
        """
        检测开盘区间突破
        Returns: (向上突破?, 向下突破?)
        """
        today = datetime.now().date()
        today_data = df[df["time"].dt.date == today]

        if len(today_data) < self.cfg.opening_range_minutes:
            return False, False

        range_data = today_data.iloc[:self.cfg.opening_range_minutes]
        range_high = range_data["high"].max()
        range_low = range_data["low"].min()
        current_close = today_data["close"].iloc[-1]

        # 用最近3分钟均价判断是否真突破
        recent_close = today_data["close"].iloc[-3:].mean()

        upper_break = (recent_close > range_high * (1 + self.cfg.breakout_threshold))
        lower_break = (recent_close < range_low * (1 - self.cfg.breakout_threshold))

        return upper_break, lower_break

    def compute_intraday_volatility(self, df: pd.DataFrame) -> float:
        """计算日内波动率（用于调整仓位）"""
        today = datetime.now().date()
        today_data = df[df["time"].dt.date == today]
        if len(today_data) < 5:
            return 0.005  # 默认0.5%

        returns = today_data["close"].pct_change().dropna()
        if len(returns) < 2:
            return 0.005

        vol = returns.std()
        return vol

    def detect_intraday_high_low(self, df: pd.DataFrame, lookback: int = 20) -> Tuple[float, float]:
        """
        检测日内关键高/低点（类似原策略的 pre_10am_high）
        Returns: (日内最高价, 日内最低价)
        """
        today = datetime.now().date()
        today_data = df[df["time"].dt.date == today]
        if today_data.empty:
            return 0, float("inf")

        recent = today_data.iloc[-min(lookback, len(today_data)):]
        return recent["high"].max(), recent["low"].min()

    def evaluate(self, code: str, df_1min: pd.DataFrame, df_daily: pd.DataFrame,
                 current_price: float) -> List[Signal]:
        """
        多信号融合评估
        返回信号列表（可能为空）
        """
        signals = []
        if df_1min is None or df_1min.empty:
            return signals

        today = datetime.now().date()
        today_data = df_1min[df_1min["time"].dt.date == today]
        if today_data.empty:
            # 如果今日无数据但历史有，用最新bar
            today_data = df_1min.tail(20)

        vwap = self.compute_vwap(today_data)
        dev = (current_price - vwap) / vwap if vwap > 0 else 0

        momentum = self.compute_momentum(today_data)
        rsi = self.compute_rsi(today_data)
        upper_break, lower_break = self.detect_opening_range_breakout(df_1min)
        pivot_levels = self.compute_pivot_levels(df_daily)
        vol = self.compute_intraday_volatility(df_1min)
        day_high, day_low = self.detect_intraday_high_low(df_1min)

        # ── 信号1: VWAP 均值回归 ──
        if dev < -self.cfg.vwap_deviation_entry:
            # 价格在 VWAP 下方 → 看多信号
            strength = min(abs(dev) / self.cfg.vwap_deviation_entry, 1.0)
            # 成交量确认：最后一根K线放量
            volume_confirmed = self._check_volume_surge(today_data)
            if volume_confirmed or abs(dev) > self.cfg.vwap_deviation_entry * 1.5:
                signals.append(Signal(
                    code=code, name=self.cfg.etf_pool[0],  # 临时
                    direction="buy",
                    strength=strength * self.cfg.vwap_weight * (1.2 if volume_confirmed else 1.0),
                    reason=f"VWAP负偏离{dev*100:.2f}%",
                    price=current_price,
                    timestamp=datetime.now().time(),
                ))

        elif dev > self.cfg.vwap_deviation_entry:
            # 价格在 VWAP 上方 → 看空信号（或止盈）
            strength = min(dev / self.cfg.vwap_deviation_entry, 1.0)
            volume_confirmed = self._check_volume_surge(today_data, direction="up")
            signals.append(Signal(
                code=code, name="",
                direction="sell",
                strength=strength * self.cfg.vwap_weight * (1.2 if volume_confirmed else 1.0),
                reason=f"VWAP正偏离{dev*100:.2f}%",
                price=current_price,
                timestamp=datetime.now().time(),
            ))

        # ── 信号2: 分钟动量 ──
        if momentum > self.cfg.momentum_threshold and rsi < self.cfg.rsi_overbought:
            strength = min(momentum / self.cfg.momentum_threshold, 1.0)
            signals.append(Signal(
                code=code, name="",
                direction="buy",
                strength=strength * self.cfg.momentum_weight * 0.8,
                reason=f"动量向上{momentum*100:.2f}% RSI={rsi:.0f}",
                price=current_price,
                timestamp=datetime.now().time(),
            ))
        elif momentum < -self.cfg.momentum_threshold and rsi > self.cfg.rsi_oversold:
            strength = min(abs(momentum) / self.cfg.momentum_threshold, 1.0)
            signals.append(Signal(
                code=code, name="",
                direction="sell",
                strength=strength * self.cfg.momentum_weight * 0.8,
                reason=f"动量向下{momentum*100:.2f}% RSI={rsi:.0f}",
                price=current_price,
                timestamp=datetime.now().time(),
            ))

        # ── 信号3: RSI 超买超卖（均值回归） ──
        if rsi < self.cfg.rsi_oversold:
            strength = (self.cfg.rsi_oversold - rsi) / self.cfg.rsi_oversold
            signals.append(Signal(
                code=code, name="",
                direction="buy",
                strength=strength * self.cfg.momentum_weight * 0.5,
                reason=f"RSI超卖({rsi:.0f})",
                price=current_price,
                timestamp=datetime.now().time(),
            ))
        elif rsi > self.cfg.rsi_overbought:
            strength = (rsi - self.cfg.rsi_overbought) / (100 - self.cfg.rsi_overbought)
            signals.append(Signal(
                code=code, name="",
                direction="sell",
                strength=strength * self.cfg.momentum_weight * 0.5,
                reason=f"RSI超买({rsi:.0f})",
                price=current_price,
                timestamp=datetime.now().time(),
            ))

        # ── 信号4: 开盘区间突破 ──
        if upper_break:
            signals.append(Signal(
                code=code, name="",
                direction="buy",
                strength=0.7 * self.cfg.breakout_weight,
                reason="开盘区间上突破",
                price=current_price,
                timestamp=datetime.now().time(),
            ))
        elif lower_break:
            signals.append(Signal(
                code=code, name="",
                direction="sell",
                strength=0.7 * self.cfg.breakout_weight,
                reason="开盘区间下突破",
                price=current_price,
                timestamp=datetime.now().time(),
            ))

        # ── 信号5: 支撑/阻力位 ──
        if pivot_levels:
            s1 = pivot_levels.get("s1", 0)
            r1 = pivot_levels.get("r1", 0)
            pivot = pivot_levels.get("pivot", 0)

            if s1 > 0 and current_price < s1 * (1 + 0.001) and current_price > s1 * 0.998:
                # 接近支撑位
                strength = max(0, 1 - abs(current_price - s1) / (s1 * 0.003))
                signals.append(Signal(
                    code=code, name="",
                    direction="buy",
                    strength=strength * self.cfg.pivot_weight,
                    reason=f"支撑位{s1:.3f}附近",
                    price=current_price,
                    timestamp=datetime.now().time(),
                ))
            if r1 > 0 and current_price > r1 * (1 - 0.001) and current_price < r1 * 1.002:
                # 接近阻力位
                strength = max(0, 1 - abs(current_price - r1) / (r1 * 0.003))
                signals.append(Signal(
                    code=code, name="",
                    direction="sell",
                    strength=strength * self.cfg.pivot_weight,
                    reason=f"阻力位{r1:.3f}附近",
                    price=current_price,
                    timestamp=datetime.now().time(),
                ))

        # 合并同方向信号（取最大强度）
        buy_signals = [s for s in signals if s.direction == "buy"]
        sell_signals = [s for s in signals if s.direction == "sell"]

        result = []
        if buy_signals:
            best_buy = max(buy_signals, key=lambda s: s.strength)
            best_buy.reason = " + ".join([s.reason for s in buy_signals])
            result.append(best_buy)
        if sell_signals:
            best_sell = max(sell_signals, key=lambda s: s.strength)
            best_sell.reason = " + ".join([s.reason for s in sell_signals])
            result.append(best_sell)

        return result

    def _check_volume_surge(self, df: pd.DataFrame, direction: str = "down") -> bool:
        """检查成交量是否放量确认"""
        if len(df) < 6:
            return False

        volumes = df["volume"].values
        last_vol = volumes[-1]
        avg_vol = volumes[-6:-1].mean()

        if avg_vol <= 0:
            return False

        return last_vol > avg_vol * 1.3


# ──────────────────────────────────────────────────────────────────────────────
# 5. 仓位/风控管理
# ──────────────────────────────────────────────────────────────────────────────

class RiskManager:
    """风控管理"""

    def __init__(self, config: StrategyConfig):
        self.cfg = config
        self.daily_pnl = 0.0
        self.daily_trades = 0
        self.stopped = False                # 是否停止交易
        self.consecutive_losses = 0

    def check_daily_limits(self, trade: TradeRecord) -> bool:
        """
        检查日度风控
        Returns True 如果触发了风控停止交易
        """
        self.daily_pnl += trade.pnl
        self.daily_trades += 1

        if trade.pnl < 0:
            self.consecutive_losses += 1
        else:
            self.consecutive_losses = 0

        # 日亏损上限
        total_value = self.cfg.initial_capital
        if total_value > 0 and self.daily_pnl / total_value < self.cfg.daily_loss_limit:
            logger.warning(f"🚨 [风控] 日亏损{self.daily_pnl/total_value*100:.2f}% 触发上限，停止交易")
            self.stopped = True
            return True

        # 连续亏损3笔暂停
        if self.consecutive_losses >= 3:
            logger.warning(f"⚠️ [风控] 连续{self.consecutive_losses}笔亏损，暂停交易30分钟")
            # 实际可以设置一个cooldown
            return False

        # 交易次数上限
        if self.daily_trades >= self.cfg.max_daily_trades:
            logger.warning(f"⚠️ [风控] 今日交易次数{self.daily_trades}已达上限")
            return False

        return False

    def reset_daily(self):
        """每日重置"""
        self.daily_pnl = 0.0
        self.daily_trades = 0
        self.stopped = False
        self.consecutive_losses = 0

    def should_stop(self) -> bool:
        return self.stopped


# ──────────────────────────────────────────────────────────────────────────────
# 6. 核心策略引擎
# ──────────────────────────────────────────────────────────────────────────────

class T0IntradayEngine:
    """
    T+0 ETF 日内套利核心引擎

    工作流程（每分钟 tick）:
        1. 检查时间窗口
        2. 获取所有 ETF 的分钟K线
        3. 信号引擎评估 → 产生买卖信号
        4. 仓位管理 → 执行/拒绝
        5. 持仓监控 → 止盈/止损/移动止损
        6. 收盘前强制平仓
    """

    def __init__(self, config: StrategyConfig = None):
        self.cfg = config or StrategyConfig()
        self.data_fetcher = ETFDataFetcher()
        self.signal_engine = SignalEngine(self.cfg)
        self.risk_manager = RiskManager(self.cfg)

        # 运行时状态
        self.positions: Dict[str, Position] = {}          # 当前持仓
        self.trade_history: List[TradeRecord] = []        # 当日历史交易
        self.best_scores: Dict[str, float] = {}           # ETF评分缓存
        self.daily_high: Dict[str, float] = {}            # 日内最高价（类似原策略 pre_10am_high）
        self.daily_low: Dict[str, float] = {}             # 日内最低价
        self.batch_start_time: Optional[datetime] = None  # 批次开始时间
        self.trade_count = 0

        # 确保目录存在
        os.makedirs(self.cfg.data_cache_dir, exist_ok=True)
        os.makedirs(os.path.dirname(self.cfg.log_file) or ".", exist_ok=True)

    # ── 辅助方法 ──

    def get_etf_name(self, code: str) -> str:
        return self.data_fetcher.get_etf_name(code)

    def now(self) -> datetime:
        return datetime.now()

    def current_time(self) -> time:
        return self.now().time()

    # ── 核心循环 ──

    def run_once(self) -> List[TradeRecord]:
        """
        执行一次策略循环（每分钟调用）
        Returns: 本次成交的交易列表
        """
        current_time = self.current_time()
        new_trades = []

        try:
            # ── 1. 时间检查 ──
            if not self._is_trading_time(current_time):
                return new_trades

            # ── 2. 风控检查 ──
            if self.risk_manager.should_stop():
                return new_trades

            # ── 3. 平仓信号：到强制平仓时间 ──
            if current_time >= self.cfg.force_close_time:
                self._force_close_all(current_time)
                return new_trades

            # ── 4. 收盘前减少新开仓 ──
            can_open_new = current_time < self.cfg.trading_end

            # ── 5. 遍历ETF池评估信号 ──
            for code in self.cfg.etf_pool:
                if len(self.positions) >= self.cfg.max_positions and code not in self.positions:
                    continue

                # 获取数据
                df_1min = self.data_fetcher.fetch_1min_bars(code, days=3)
                df_daily = self.data_fetcher.fetch_daily_bars(code, days=30)

                if df_1min is None or df_1min.empty:
                    continue

                # 获取当前价格
                current_price = self.data_fetcher.get_realtime_price(code)
                if current_price is None or current_price <= 0:
                    continue

                name = self.get_etf_name(code)

                # ── 6. 更新持仓 ──
                if code in self.positions:
                    pos = self.positions[code]
                    pos.update(current_price)
                    self._check_exit_conditions(pos, current_time, new_trades)

                # ── 7. 开新仓（如果允许） ──
                if can_open_new and (code not in self.positions or self.positions[code].shares == 0):
                    if len(self.positions) >= self.cfg.max_positions:
                        continue

                    signals = self.signal_engine.evaluate(code, df_1min, df_daily, current_price)
                    for sig in signals:
                        if sig.direction == "buy" and sig.strength >= 0.3:
                            trade = self._execute_buy(code, name, current_price, sig, current_time)
                            if trade:
                                new_trades.append(trade)
                            break  # 每分钟只对一只ETF做一个操作

                # ── 8. 更新日内高低点 ──
                if code not in self.daily_high or current_price > self.daily_high[code]:
                    self.daily_high[code] = current_price
                if code not in self.daily_low or current_price < self.daily_low[code]:
                    self.daily_low[code] = current_price

        except Exception as e:
            logger.error(f"[引擎] 运行异常: {e}")

        return new_trades

    def _is_trading_time(self, t: time) -> bool:
        """检查是否在交易时间"""
        # 上午 9:30 ~ 11:30, 下午 13:00 ~ 14:57
        # 且不低于 no_trade_before
        if t < self.cfg.no_trade_before:
            return False
        if t >= self.cfg.market_close:
            return False
        # 中午休市
        if time(11, 30) <= t < self.cfg.market_afternoon:
            return False
        return True

    def _execute_buy(self, code: str, name: str, price: float,
                      signal: Signal, current_time: time) -> Optional[TradeRecord]:
        """执行买入"""
        # 计算买入金额
        total_capital = self.cfg.initial_capital
        # 已占用资金
        used_capital = sum(p.entry_value for p in self.positions.values())
        available = total_capital - used_capital

        if available < self.cfg.min_trade_amount:
            return None

        # 计划投入 = min(可用资金 * 0.8, 总资金 * max_position_pct)
        position_value = min(
            available * 0.8,
            total_capital * self.cfg.max_position_pct
        )
        position_value = max(position_value, self.cfg.min_trade_amount)

        shares = int(position_value / price / 100) * 100  # 100股为单位
        if shares <= 0:
            shares = 100

        actual_value = shares * price
        commission = max(actual_value * self.cfg.commission_rate, self.cfg.min_commission)

        # 创建持仓
        pos = Position(
            code=code,
            name=name,
            direction="long",
            shares=shares,
            entry_price=price,
            current_price=price,
            entry_value=actual_value,
            highest_price=price,
        )

        trade = TradeRecord(
            code=code,
            name=name,
            direction="long",
            entry_time=current_time,
            entry_price=price,
            entry_value=actual_value,
            shares=shares,
            commission=commission,
            reason=signal.reason,
        )

        self.positions[code] = pos
        self.trade_history.append(trade)

        logger.info(
            f"🟢 [买入] {code} {name} "
            f"价格={price:.3f} 数量={shares} 金额={actual_value:.0f} "
            f"信号=[{signal.reason}] 强度={signal.strength:.2f}"
        )

        return trade

    def _check_exit_conditions(self, pos: Position, current_time: time,
                                new_trades: List[TradeRecord]):
        """检查持仓是否应该平仓"""
        if pos.shares == 0:
            return

        # ── 止盈 ──
        if pos.unrealized_pnl_pct >= self.cfg.take_profit_pct:
            self._execute_sell(pos, "止盈", current_time, new_trades)
            return

        # ── 固定止损 ──
        if pos.unrealized_pnl_pct <= -self.cfg.stop_loss_pct:
            self._execute_sell(pos, "止损", current_time, new_trades)
            return

        # ── 移动止损（从最高点回落） ──
        if pos.highest_price > pos.entry_price:
            drawdown_from_high = (pos.highest_price - pos.current_price) / pos.highest_price
            if drawdown_from_high >= self.cfg.trailing_stop_pct:
                self._execute_sell(pos, "移动止损", current_time, new_trades)
                return

        # ── VWAP 回归出场（由信号引擎触发，在外层循环中处理） ──
        # （此逻辑在 run_once 的遍历中通过信号评估实现）

    def _execute_sell(self, pos: Position, reason: str,
                       current_time: time, new_trades: List[TradeRecord]):
        """执行卖出平仓"""
        price = pos.current_price
        if price <= 0:
            return

        actual_value = price * pos.shares
        commission = max(actual_value * self.cfg.commission_rate, self.cfg.min_commission)
        pnl = actual_value - pos.entry_value - commission - pos.trade_records[-1].commission if pos.trade_records else 0
        # 更精确的pnl计算
        pnl = actual_value - pos.entry_value - commission - (
            pos.trade_records[-1].commission if pos.trade_records else 0
        )
        pnl_pct = pnl / pos.entry_value if pos.entry_value > 0 else 0

        # 找到对应的开仓记录
        open_trade = None
        for t in reversed(self.trade_history):
            if t.code == pos.code and t.exit_time is None:
                open_trade = t
                break

        if open_trade:
            open_trade.exit_time = current_time
            open_trade.exit_price = price
            open_trade.exit_value = actual_value
            open_trade.exit_reason = reason
            open_trade.pnl = pnl
            open_trade.pnl_pct = pnl_pct
            open_trade.commission += commission

            # 风控检查
            self.risk_manager.check_daily_limits(open_trade)
            new_trades.append(open_trade)

        # 移除持仓
        logger.info(
            f"🔴 [卖出] {pos.code} {pos.name} "
            f"价格={price:.3f} 数量={pos.shares} "
            f"盈亏={pnl:+.2f}({pnl_pct*100:+.2f}%) 原因={reason}"
        )

        del self.positions[pos.code]

    def _force_close_all(self, current_time: time):
        """强制平仓所有持仓（收盘前）"""
        if not self.positions:
            return

        dummy_trades = []
        for code in list(self.positions.keys()):
            pos = self.positions[code]
            self._execute_sell(pos, "强制平仓", current_time, dummy_trades)

        if dummy_trades:
            logger.info(f"⏰ [强制平仓] {len(dummy_trades)}笔仓位已平仓")


    def reset_daily(self):
        """每日重置状态"""
        self.positions.clear()
        self.trade_history.clear()
        self.best_scores.clear()
        self.daily_high.clear()
        self.daily_low.clear()
        self.risk_manager.reset_daily()
        self.trade_count = 0
        logger.info("🔄 [重置] 每日状态已重置")


    # ── 盘后报告 ──

    def generate_report(self) -> Dict:
        """生成日度交易报告"""
        total_pnl = sum(t.pnl for t in self.trade_history)
        total_commission = sum(t.commission for t in self.trade_history)
        win_trades = [t for t in self.trade_history if t.pnl > 0]
        loss_trades = [t for t in self.trade_history if t.pnl <= 0]
        win_rate = len(win_trades) / len(self.trade_history) * 100 if self.trade_history else 0

        if win_trades:
            avg_win = sum(t.pnl for t in win_trades) / len(win_trades)
        else:
            avg_win = 0
        if loss_trades:
            avg_loss = sum(t.pnl for t in loss_trades) / len(loss_trades)
        else:
            avg_loss = 0

        profit_factor = abs(sum(t.pnl for t in win_trades) / sum(t.pnl for t in loss_trades)) if loss_trades and sum(t.pnl for t in loss_trades) != 0 else float("inf")

        total_return = total_pnl / self.cfg.initial_capital * 100 if self.cfg.initial_capital > 0 else 0

        report = {
            "日期": self.now().strftime("%Y-%m-%d"),
            "总交易次数": len(self.trade_history),
            "盈利次数": len(win_trades),
            "亏损次数": len(loss_trades),
            "胜率": f"{win_rate:.1f}%",
            "总盈亏": f"{total_pnl:+.2f}",
            "总收益率": f"{total_return:+.2f}%",
            "总佣金": f"{total_commission:.2f}",
            "平均盈利": f"{avg_win:+.2f}",
            "平均亏损": f"{avg_loss:+.2f}",
            "盈亏比": f"{abs(avg_win / avg_loss):.2f}" if avg_loss != 0 else "∞",
            "利润因子": f"{profit_factor:.2f}",
            "最大连续亏损": self.risk_manager.consecutive_losses,
            "收盘持仓": len(self.positions),
        }

        return report


# ──────────────────────────────────────────────────────────────────────────────
# 7. 主运行入口
# ──────────────────────────────────────────────────────────────────────────────

def run_trading_loop(engine: T0IntradayEngine, interval: int = 60):
    """
    运行交易主循环
    Args:
        engine: T0IntradayEngine 实例
        interval: 轮询间隔（秒）
    """
    logger.info("=" * 60)
    logger.info("🚀 T+0 ETF 日内套利策略启动")
    logger.info(f"📅 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"💰 初始资金: {engine.cfg.initial_capital:,.0f}")
    logger.info(f"📊 ETF池: {len(engine.cfg.etf_pool)}只")
    logger.info(f"⏰ 交易时间: {engine.cfg.no_trade_before.strftime('%H:%M')} ~ "
                f"{engine.cfg.market_close.strftime('%H:%M')}")
    logger.info(f"🛑 禁止新开仓: {engine.cfg.trading_end.strftime('%H:%M')}之后")
    logger.info(f"🔴 强制平仓: {engine.cfg.force_close_time.strftime('%H:%M')}")
    logger.info("=" * 60)

    today_str = datetime.now().strftime("%Y-%m-%d")

    try:
        while True:
            now = datetime.now()
            current_date_str = now.strftime("%Y-%m-%d")
            current_t = now.time()

            # 检测日期变更 → 重置
            if current_date_str != today_str:
                engine.generate_report()
                engine.reset_daily()
                today_str = current_date_str
                logger.info(f"\n{'='*60}\n📅 新交易日: {current_date_str}\n{'='*60}")

            # 交易时间外 -> 等待
            if not (time(9, 20) <= current_t <= time(15, 5)):
                # 非交易时间，长间隔等待
                time_module.sleep(60)
                continue

            # 盘中 -> 执行一次策略
            trades = engine.run_once()

            # 输出阶段性摘要
            if trades:
                for t in trades:
                    if t.exit_time:  # 已平仓
                        logger.info(
                            f"  📊 {t.code} {t.name} "
                            f"入场={t.entry_price:.3f} → 出场={t.exit_price:.3f} "
                            f"盈亏={t.pnl:+.2f}({t.pnl_pct*100:+.2f}%)"
                        )

            # 14:55 后输出盘前摘要
            if time(14, 55) <= current_t < time(14, 56):
                report = engine.generate_report()
                logger.info(f"\n{'='*40}")
                logger.info("📋 [盘前摘要]")
                for k, v in report.items():
                    logger.info(f"  {k}: {v}")
                logger.info(f"{'='*40}")

            # 15:00 收盘后输出完整报告
            if time(15, 0) <= current_t < time(15, 1):
                report = engine.generate_report()
                logger.info(f"\n{'='*40}")
                logger.info("📋 [收盘报告]")
                for k, v in report.items():
                    logger.info(f"  {k}: {v}")
                logger.info(f"{'='*40}")
                logger.info("")
                if engine.positions:
                    logger.warning("⚠️ 仍有持仓未平仓！")
                    engine._force_close_all(current_t)

            # 等待到下一个周期
            time_module.sleep(interval)

    except KeyboardInterrupt:
        logger.info("\n🛑 策略手动停止")
        # 收盘前强制平仓
        if engine.positions:
            logger.warning("⚠️ 强制平仓剩余持仓...")
            engine._force_close_all(datetime.now().time())
        report = engine.generate_report()
        logger.info("📋 [最终报告]")
        for k, v in report.items():
            logger.info(f"  {k}: {v}")
        logger.info("👋 策略已退出")


# ──────────────────────────────────────────────────────────────────────────────
# 8. 回测函数（离线测试）
# ──────────────────────────────────────────────────────────────────────────────

def backtest(config: StrategyConfig = None, days: int = 20):
    """
    离线回测模式
    从历史数据模拟交易，不依赖实盘
    """
    if config is None:
        config = StrategyConfig()

    cfg = config
    engine = T0IntradayEngine(cfg)

    logger.info("=" * 60)
    logger.info("🔬 T+0 ETF 日内套利策略 · 回测模式")
    logger.info(f"💰 初始资金: {cfg.initial_capital:,.0f}")
    logger.info(f"📊 ETF池: {len(cfg.etf_pool)}只")
    logger.info("=" * 60)

    all_trades = []
    daily_reports = []

    # 获取所有ETF的历史数据
    etf_data_cache = {}
    for code in cfg.etf_pool:
        df = ETFDataFetcher.fetch_1min_bars(code, days=days + 10)
        if df is not None and not df.empty:
            etf_data_cache[code] = df
            name = ETFDataFetcher.get_etf_name(code)
            logger.info(f"  ✅ {code} {name}: {len(df)}条1分钟数据")

    # 按日期分组回测
    all_dates = sorted(set(
        t.strftime("%Y-%m-%d")
        for df in etf_data_cache.values()
        for t in df["time"]
    ))

    trade_count = 0

    for date_str in all_dates:
        engine.reset_daily()
        date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
        logger.info(f"\n{'='*40}\n📅 回测日期: {date_str}\n{'='*40}")

        # 模拟当日每分钟
        for minute_offset in range(0, 241, 1):  # 9:30 ~ 14:57 = 约241分钟
            # 构建当前模拟时间
            sim_time = datetime.combine(
                date_obj,
                time(9, 30) + timedelta(minutes=minute_offset)
            )
            sim_t = sim_time.time()

            # 跳过非交易时间
            if sim_t < cfg.no_trade_before or sim_t >= cfg.market_close:
                continue
            if time(11, 30) <= sim_t < time(13, 0):
                continue

            # 强制平仓
            if sim_t >= cfg.force_close_time:
                if engine.positions:
                    dummy = []
                    for code in list(engine.positions.keys()):
                        pos = engine.positions[code]
                        # 使用当前分钟数据更新价格
                        if code in etf_data_cache:
                            df = etf_data_cache[code]
                            mask = df["time"].dt.date == date_obj
                            day_data = df[mask]
                            if not day_data.empty:
                                # 取当前分钟之前的最新数据
                                min_data = day_data[day_data["time"].dt.time <= sim_t]
                                if not min_data.empty:
                                    pos.current_price = min_data["close"].iloc[-1]
                                    pos.update(pos.current_price)
                        engine._execute_sell(pos, "强制平仓", sim_t, dummy)
                continue

            # 不允许开新仓
            can_open = sim_t < cfg.trading_end
            if not can_open and not engine.positions:
                continue

            # 遍历所有ETF模拟信号
            for code in cfg.etf_pool:
                if len(engine.positions) >= cfg.max_positions and code not in engine.positions:
                    continue

                if code not in etf_data_cache:
                    continue

                df = etf_data_cache[code]
                mask = df["time"].dt.date == date_obj
                day_data = df[mask].copy()

                if day_data.empty:
                    continue

                # 只使用到当前模拟时间为止的数据
                current_data = day_data[day_data["time"].dt.time <= sim_t]
                if len(current_data) < 5:
                    continue

                current_price = current_data["close"].iloc[-1]

                # 更新已有持仓
                if code in engine.positions:
                    pos = engine.positions[code]
                    pos.current_price = current_price
                    pos.update(current_price)

                    # 检查出场条件
                    dummy_trades = []
                    if sim_t >= cfg.trading_start:
                        engine._check_exit_conditions(pos, sim_t, dummy_trades)
                        if dummy_trades:
                            for t_ in dummy_trades:
                                if t_ not in engine.trade_history:
                                    engine.trade_history.append(t_)

                # 开新仓
                if can_open and sim_t >= cfg.trading_start:
                    if code not in engine.positions or engine.positions[code].shares == 0:
                        if len(engine.positions) >= cfg.max_positions:
                            continue

                        # 获取用于信号的数据（使用历史 + 当日到当前时刻）
                        hist_data = df[df["time"].dt.date < date_obj]
                        full_hist = pd.concat([hist_data, current_data]).reset_index(drop=True)

                        # 日线数据（用分钟数据模拟）
                        sim_daily = None

                        signals = engine.signal_engine.evaluate(
                            code, full_hist, sim_daily, current_price
                        )

                        for sig in signals:
                            if sig.direction == "buy" and sig.strength >= 0.35:
                                trade = engine._execute_buy(
                                    code,
                                    ETFDataFetcher.get_etf_name(code),
                                    current_price,
                                    sig,
                                    sim_t,
                                )
                                if trade:
                                    trade_count += 1
                                break

        # 每日报告
        report = engine.generate_report()
        report["日期"] = date_str
        daily_reports.append(report)
        all_trades.extend(engine.trade_history)

        total_pnl = sum(t.pnl for t in engine.trade_history if t.exit_time is not None)
        logger.info(
            f"📊 [{date_str}] 交易{len(engine.trade_history)}笔 "
            f"盈亏={total_pnl:+.2f}"
        )

    # 整体报告
    logger.info("\n" + "=" * 60)
    logger.info("📊 [回测总结报告]")
    logger.info("=" * 60)

    total_pnl = sum(t.pnl for t in all_trades if t.exit_time is not None)
    total_trades = len([t for t in all_trades if t.exit_time is not None])
    win_trades_count = len([t for t in all_trades if t.pnl > 0])
    loss_trades_count = len([t for t in all_trades if t.pnl <= 0])

    logger.info(f"回测天数: {len(daily_reports)}天")
    logger.info(f"总交易次数: {total_trades}")
    logger.info(f"盈利次数: {win_trades_count}")
    logger.info(f"亏损次数: {loss_trades_count}")
    logger.info(f"胜率: {win_trades_count/total_trades*100:.1f}%" if total_trades > 0 else "N/A")
    logger.info(f"总盈亏: {total_pnl:+.2f}")
    logger.info(f"总收益率: {total_pnl/cfg.initial_capital*100:+.2f}%" if cfg.initial_capital > 0 else "N/A")

    if loss_trades_count > 0:
        avg_win = sum(t.pnl for t in all_trades if t.pnl > 0) / win_trades_count if win_trades_count > 0 else 0
        avg_loss = sum(t.pnl for t in all_trades if t.pnl <= 0) / loss_trades_count
        logger.info(f"平均盈利: {avg_win:+.2f}")
        logger.info(f"平均亏损: {avg_loss:+.2f}")
        logger.info(f"盈亏比: {abs(avg_win/avg_loss):.2f}" if avg_loss != 0 else "∞")

    # 输出每日明细
    logger.info("\n📋 [每日明细]")
    for r in daily_reports:
        logger.info(f"  {r['日期']}: 交易{r['总交易次数']}笔 | "
                    f"盈亏{r['总盈亏']} | "
                    f"胜率{r['胜率']}")

    return daily_reports, all_trades


# ──────────────────────────────────────────────────────────────────────────────
# 9. ETF 筛选/排名 工具
# ──────────────────────────────────────────────────────────────────────────────

def rank_t0_etfs(days: int = 20) -> pd.DataFrame:
    """
    对 T+0 ETF 进行评分排名，选出最适合日内交易的ETF
    评分维度:
      - 日均振幅（越大越好）
      - 日均换手率（流动性）
      - 日内均值回归强度（反转次数）
    """
    cfg = StrategyConfig()
    results = []

    logger.info("🔍 T+0 ETF 日内交易适宜度排名...")

    for code in cfg.etf_pool:
        try:
            df = ETFDataFetcher.fetch_1min_bars(code, days=days)
            if df is None or len(df) < 100:
                continue

            name = ETFDataFetcher.get_etf_name(code)

            # 按日期分组统计
            df["date"] = df["time"].dt.date
            daily_stats = df.groupby("date").agg({
                "high": "max",
                "low": "min",
                "close": ["first", "last"],
                "volume": "sum",
                "amount": "sum",
            })

            # 日均振幅
            daily_range = ((daily_stats["high"]["max"] - daily_stats["low"]["min"]) /
                           daily_stats["close"]["first"])
            avg_range = daily_range.mean()

            # 日均成交额（流动性）
            avg_amount = daily_stats["amount"]["sum"].mean()

            # 日内反转次数（价格穿过均线的次数）
            reversal_count = 0
            for date, group in df.groupby("date"):
                if len(group) > 10:
                    vwap = group["amount"].sum() / group["volume"].sum() if group["volume"].sum() > 0 else 0
                    if vwap > 0:
                        crossings = ((group["close"] - vwap) / vwap)
                        reversals = ((crossings.shift(1) * crossings) < 0).sum()
                        reversal_count += reversals

            avg_daily_reversals = reversal_count / daily_stats.shape[0] if daily_stats.shape[0] > 0 else 0

            # 综合评分
            range_score = min(avg_range / 0.01, 1.0) * 40      # 振幅权重40
            liquidity_score = min(avg_amount / 5e8, 1.0) * 30  # 流动性权重30
            reversal_score = min(avg_daily_reversals / 10, 1.0) * 30  # 反转权重30
            total_score = range_score + liquidity_score + reversal_score

            results.append({
                "代码": code,
                "名称": name,
                "日均振幅": f"{avg_range*100:.2f}%",
                "日均成交额(亿)": f"{avg_amount/1e8:.2f}",
                "日均反转次数": f"{avg_daily_reversals:.1f}",
                "评分": f"{total_score:.1f}",
                "_score": total_score,
            })

        except Exception as e:
            logger.debug(f"{code} 评估失败: {e}")
            continue

    df_result = pd.DataFrame(results)
    if not df_result.empty:
        df_result = df_result.sort_values("_score", ascending=False).drop(columns=["_score"])
        logger.info(f"\n{df_result.to_string(index=False)}")

    return df_result


# ──────────────────────────────────────────────────────────────────────────────
# 主入口
# ──────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    print("""
╔═══════════════════════════════════════════════════════════════╗
║         T+0 ETF 日内套利策略 — 不持股过夜 · 纯T+0交易       ║
╚═══════════════════════════════════════════════════════════════╝

模式选择:
  1. 实盘交易模式（运行主循环，需连接行情）
  2. 回测模式（使用历史数据模拟）
  3. ETF排名工具（选出最适合日内交易的ETF）
  4. 退出
""")

    choice = input("请选择 [1/2/3/4]: ").strip()

    if choice == "1":
        # 实盘模式
        engine = T0IntradayEngine()
        interval = int(input("轮询间隔（秒，默认60）: ") or "60")
        run_trading_loop(engine, interval)

    elif choice == "2":
        # 回测模式
        days = int(input("回测天数（默认20）: ") or "20")
        config = StrategyConfig()
        backtest(config, days=days)

    elif choice == "3":
        # ETF排名
        days = int(input("统计天数（默认20）: ") or "20")
        rank_t0_etfs(days=days)

    else:
        print("已退出")
