"""
Clenow Momentum —— 《Stocks on the Move》(Andreas F. Clenow, 2015) 策略实现
================================================================================
作者在 ACIES Asset Management 实盘运行约 20 年的股票动量模型。核心只有 5 条规则：
  1) 趋势过滤：股价必须在 100 日简单移动均线之上
  2) 跳空过滤：过去 90 个交易日内，单日相对缺口 >= 15% 的股票剔除（防并购/财报暴雷）
  3) 排序因子：过去 90 个交易日「对数收盘价」线性回归斜率 -> 年化 -> (可选)乘 R^2
  4) 选头部：按分数排序取前 20%（书里也讨论过固定只数，如 20~100 只）
  5) 仓位管理：股数 = 账户权益 * 0.001 / ATR(20)  —— 即单票日均波动约影响账户 0.1%
  交易节奏：每周三调仓；跌破 100 日均线即卖；离开指数成分即卖。

《Trading Evolved》(2019) 里作者给出的是「改进版」参数：
  125 日回归窗口 / Top 30 / 逆波动率加权 / 20 日波动 / SPX 200 日均线择时 /
  最低分数门槛 40 / 每月调仓。两者都在本文件的 Config 里作为开关。

用法：
    # 行情数据：index=交易日, columns=各股票, 值=复权后价格
    daily = pd.DataFrame(...)      # close
    high, low = pd.DataFrame(...)  # 同形状的 high / low（算 ATR 用）
    equity = run_backtest(daily, high, low, spx_close=daily_idx)
    print(equity.tail())
    stats = performance(equity)
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd


# ----------------------------------------------------------------------------
# 配置
# ----------------------------------------------------------------------------
@dataclass
class Config:
    # --- 排序因子 ---
    mom_window: int = 90            # 书原版 90；Trading Evolved 用 125
    use_r2: bool = True             # 是否乘 R^2（拟合优度调整）
    min_score: float = -1e9         # 最低分数门槛（Trading Evolved 用 40）

    # --- 过滤 ---
    ma_window: int = 100            # 趋势过滤均线
    gap_pct: float = 0.15           # 跳空阈值
    gap_window: int = 90            # 回看跳空的窗口
    min_price: float = 5.0          # 最低股价（可交易性）
    min_history: int = 252          # 最短历史（上市不满一年的剔除）

    # --- 组合构建 ---
    top_pct: float = 0.20           # 取排名前 20%
    min_positions: int = 20         # 至少持有多少只（不足则按可用数量）
    max_positions: int = 100        # 最多持有多少只
    weight_mode: str = "atr"        # "atr" = 书原版；"invvol" = Trading Evolved

    # --- 风险 ---
    risk_per_trade: float = 0.001   # 单票 ATR 风险预算（0.1% 权益）
    atr_window: int = 20
    vol_window: int = 20            # invvol 模式的波动窗口
    max_per_stock: float = 0.10     # 单票市值占比上限
    max_gross: float = 1.00         # 总敞口上限（>1 即杠杆）

    # --- 市场择时（可选） ---
    market_filter: bool = False     # True 时需要指数在 200 日均线之上才开新仓
    market_ma: int = 200

    # --- 交易成本 ---
    cost_bps: float = 10.0          # 单边成本（基点）
    rebalance_weekday: int = 2      # 0=周一 ... 2=周三（书里用周三）


# ----------------------------------------------------------------------------
# 因子计算
# ----------------------------------------------------------------------------
def momentum_score(ts: pd.Series, use_r2: bool = True) -> float:
    """年化指数回归斜率（对数价格线性回归），可乘 R^2。对应书里唯一排序因子。"""
    s = np.asarray(ts, dtype=float)
    s = s[np.isfinite(s) & (s > 0)]
    if len(s) < 10:
        return np.nan
    x = np.arange(len(s), dtype=float)
    slope, intercept = np.polyfit(x, np.log(s), 1)
    annualized = (np.power(np.exp(slope), 252) - 1) * 100
    if not use_r2:
        return annualized
    # R^2
    yhat = slope * x + intercept
    y = np.log(s)
    ss_res = np.sum((y - yhat) ** 2)
    ss_tot = np.sum((y - y.mean()) ** 2)
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return annualized * r2


def compute_r2(ts: pd.Series) -> float:
    s = np.asarray(ts, dtype=float)
    s = s[np.isfinite(s) & (s > 0)]
    if len(s) < 10:
        return np.nan
    x = np.arange(len(s), dtype=float)
    slope, intercept = np.polyfit(x, np.log(s), 1)
    y = np.log(s)
    ss_res = np.sum((y - (slope * x + intercept)) ** 2)
    ss_tot = np.sum((y - y.mean()) ** 2)
    return 1 - ss_res / ss_tot if ss_tot > 0 else 0.0


def atr_series(high, low, close, n: int = 20):
    """ATR(True Range 的 n 日简单均值)。输入可以是 Series 也可以是 DataFrame（逐列计算）。"""
    prev_close = close.shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    if isinstance(tr1, pd.DataFrame):
        tr = tr1.copy()
        for other in (tr2, tr3):
            tr = tr.combine(other, np.fmax)
    else:
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def has_big_gap(close: pd.Series, gap_pct: float = 0.15, window: int = 90) -> bool:
    """近 window 个交易日内是否出现过 >= gap_pct 的单日缺口（Trading Evolved 版用 3 日，
    书 / 社区标准实现用 1 日）。"""
    c = close.dropna().tail(window + 1).values
    if len(c) < 3:
        return True
    ret = c[1:] / c[:-1] - 1.0
    return bool(np.max(np.abs(ret)) >= gap_pct)


# ----------------------------------------------------------------------------
# 回测引擎
# ----------------------------------------------------------------------------
def _rebalance_dates(index: pd.DatetimeIndex, weekday: int) -> pd.DatetimeIndex:
    out = []
    seen = set()
    for d in index:
        wk = d.isocalendar()
        key = (wk[0], wk[1])
        if key in seen:
            continue
        if d.dayofweek == weekday:
            seen.add(key)
            out.append(d)
    # 若某周没有目标星期（节假日），退化为该周最后一个交易日
    return pd.DatetimeIndex(out)


def run_backtest(
    close: pd.DataFrame,
    high: pd.DataFrame = None,
    low: pd.DataFrame = None,
    index_close: pd.Series = None,
    cfg: Config = None,
    initial_equity: float = 1_000_000.0,
    verbose: bool = False,
) -> pd.DataFrame:
    """返回 equity 曲线 DataFrame(date, equity, n_positions, gross)。

    close/high/low: index 为交易日, columns 为标的。价格必须已做复权处理。
    index_close: 市场基准的收盘（择时用），不提供则忽略 market_filter。
    """
    cfg = cfg or Config()
    close = close.sort_index()
    high = high if high is not None else close
    low = low if low is not None else close

    if cfg.market_filter and index_close is None:
        raise ValueError("market_filter=True 需要提供 index_close")

    mkt_ma = index_close.rolling(cfg.market_ma).mean() if index_close is not None else None

    ma = close.rolling(cfg.ma_window).mean()
    atr = atr_series(high, low, close, cfg.atr_window)
    vol = close.pct_change().rolling(cfg.vol_window).std()

    reb_dates = _rebalance_dates(close.index, cfg.rebalance_weekday)

    cash = initial_equity
    positions: dict[str, float] = {}   # ticker -> shares
    rows = []

    for d in close.index:
        px = close.loc[d]

        # 每日：跌破 100 日均线 -> 立刻清仓（风控在两次调仓之间也执行）
        for t in list(positions):
            p = px.get(t)
            m = ma.loc[d].get(t)
            if pd.isna(p) or pd.isna(m):
                continue
            if p < m:
                cost = positions[t] * p * cfg.cost_bps / 1e4
                cash += positions[t] * p - cost
                del positions[t]
                if verbose:
                    print(f"{d.date()} SELL(MA) {t} @ {p:.2f}")

        equity = cash + sum(sh * px.get(t, np.nan) for t, sh in positions.items()
                            if pd.notna(px.get(t, np.nan)))

        if d in reb_dates:
            hist = close.loc[:d]

            # ---- 1. 可交易域 ----
            eligible = []
            for t in close.columns:
                s = hist[t].dropna()
                if len(s) < max(cfg.min_history, cfg.ma_window + cfg.mom_window):
                    continue
                last = s.iloc[-1]
                if last < cfg.min_price:
                    continue
                if pd.isna(ma.loc[d].get(t)) or last < ma.loc[d][t]:
                    continue          # 规则 1：必须站上 100 日均线
                if has_big_gap(s, cfg.gap_pct, cfg.gap_window):
                    continue          # 规则 2：跳空过滤
                eligible.append(t)

            # ---- 2. 排序 ----
            scores = {
                t: momentum_score(hist[t].tail(cfg.mom_window), cfg.use_r2)
                for t in eligible
            }
            scores = pd.Series(scores).dropna()
            scores = scores[scores >= cfg.min_score]
            if len(scores) == 0:
                rows.append(dict(date=d, equity=equity, n_positions=len(positions), gross=0.0))
                continue

            n_target = int(np.clip(round(len(scores) * cfg.top_pct),
                                   cfg.min_positions, cfg.max_positions))
            targets = scores.sort_values(ascending=False).head(n_target).index.tolist()

            # ---- 3. 卖出：不在目标池里 ----
            for t in list(positions):
                if t not in targets:
                    p = px.get(t)
                    if pd.isna(p):
                        continue
                    cash += positions[t] * p * (1 - cfg.cost_bps / 1e4)
                    del positions[t]

            # ---- 4. 权重 / 手数 ----
            can_open = True
            if cfg.market_filter and mkt_ma is not None:
                can_open = bool(index_close.loc[d] > mkt_ma.loc[d])

            equity_now = cash + sum(
                sh * px.get(t, np.nan) for t, sh in positions.items()
                if pd.notna(px.get(t, np.nan))
            )

            if cfg.weight_mode == "invvol":
                iv = 1.0 / vol.loc[d][targets].replace(0, np.nan)
                iv = iv.dropna()
                weights = iv / iv.sum()
            else:
                weights = None  # atr 模式按每票 ATR 预算独立定股数

            gross = 0.0
            for t in targets:
                p = px.get(t)
                a = atr.loc[d].get(t)
                if pd.isna(p) or pd.isna(a) or a <= 0:
                    continue
                if cfg.weight_mode == "invvol":
                    target_value = equity_now * float(weights.get(t, 0.0)) * min(1.0, cfg.max_gross)
                    shares = target_value / p
                else:
                    # 书原版：权益 * 0.001 / ATR
                    shares = (equity_now * cfg.risk_per_trade) / a
                    # 单票市值上限
                    shares = min(shares, equity_now * cfg.max_per_stock / p)
                cur = positions.get(t, 0.0)
                if not can_open and cur == 0:
                    continue                       # 择时关闭时不新开
                delta = shares - cur
                if abs(delta) * p < 1e-6:
                    continue
                turnover = abs(delta) * p
                if delta > 0:
                    cash -= turnover * (1 + cfg.cost_bps / 1e4)
                else:
                    cash += turnover * (1 - cfg.cost_bps / 1e4)
                positions[t] = shares
                gross += shares * p

                if verbose:
                    act = "BUY" if delta > 0 else "TRIM"
                    print(f"{d.date()} {act} {t} {delta:+.2f}sh @ {p:.2f} score={scores[t]:.1f}")

            equity = cash + sum(
                sh * px.get(t, np.nan) for t, sh in positions.items()
                if pd.notna(px.get(t, np.nan))
            )
            rows.append(dict(date=d, equity=equity, n_positions=len(positions), gross=gross / max(equity, 1e-9)))

    return pd.DataFrame(rows).set_index("date")


# ----------------------------------------------------------------------------
# 绩效
# ----------------------------------------------------------------------------
def performance(eq: pd.DataFrame, rf: float = 0.0) -> dict:
    s = eq["equity"].dropna()
    ret = s.pct_change().dropna()
    years = (s.index[-1] - s.index[0]).days / 365.25
    cagr = (s.iloc[-1] / s.iloc[0]) ** (1 / years) - 1 if years > 0 else np.nan
    ann_vol = ret.std() * np.sqrt(252)
    sharpe = (cagr - rf) / ann_vol if ann_vol > 0 else np.nan
    dd = s / s.cummax() - 1
    return dict(
        CAGR=cagr, AnnVol=ann_vol, Sharpe=sharpe,
        MaxDD=dd.min(), Calmar=cagr / abs(dd.min()) if dd.min() < 0 else np.nan,
        Start=str(s.index[0].date()), End=str(s.index[-1].date()),
        Final=s.iloc[-1],
    )


if __name__ == "__main__":
    # 合成数据自检：随机游走 + 部分强趋势票
    rng = np.random.default_rng(7)
    n, k = 1500, 60
    idx = pd.bdate_range("2016-01-01", periods=n)
    base = np.exp(np.cumsum(rng.normal(0.0003, 0.012, (n, k)), axis=0)) * 100
    base[:, :5] *= np.exp(np.linspace(0, 1.2, n))[:, None]   # 5 只强趋势
    close = pd.DataFrame(base, index=idx, columns=[f"S{i:02d}" for i in range(k)])
    high = close * (1 + rng.uniform(0, 0.02, close.shape))
    low = close * (1 - rng.uniform(0, 0.02, close.shape))
    mkt = close.mean(axis=1)

    eq = run_backtest(close, high, low, mkt, Config(market_filter=True))
    print(eq.head())
    print(eq.tail())
    for kk, v in performance(eq).items():
        print(f"{kk:>8}: {v}")
