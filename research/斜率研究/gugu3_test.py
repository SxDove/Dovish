# -*- coding: utf-8 -*-
"""
咕咕嘎嘎3.0（聚宽版）打法模块化测试 — 拆分 + 组合。

买入组件（源码 PT-咕咕嘎嘎3.0-低日志.py 统一条件）：
  C1 A10>0          C2 A20>0 或 近3日&5日增长   C3 A5 回调企稳（5日净跌+今日回升）
  C4 收阳线          C5 动量 R²≥0.4（20日对数加权回归）
卖出组件（盘中监控）：
  S0 条件消失（A10≤0 或 A20≤0）
  S1 暴涨≥7%        S2 A5>45° 且当日≤0.3%滞涨    S3 买入3日内A5连续衰减
  S4 累计止盈≥30%    S5 动态ATR止损 max(最高-2×ATR, 最高×94%)    S6 时间止损5日无涨幅

测试 1: 各买入组件单独做信号 → 未来5/10日收益（事件研究）
测试 2: 买入组合变体 × 卖出=基础+全卖
测试 3: 全买入 × 卖出组件逐项叠加
口径: 收盘价成交（信号日次日买入/触发当日卖出）、无费用、样本内
"""

from pathlib import Path
import pandas as pd
import numpy as np

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 260)

GROUPS = {
    "成长波动": ["科技", "新能源", "高端制造", "海外"],
    "消费慢牛": ["策略", "消费", "医药"],
    "周期脉冲": ["周期", "金融"],
    "防守稳健": ["交运公用"],
    "商品避险": ["商品"],
}


def load_all():
    manifest = pd.read_csv(HERE / "大池子" / "manifest.csv", encoding="utf-8-sig")
    dfs = {}
    for _, m in manifest.iterrows():
        df = pd.read_csv(HERE / "大池子" / f"{m['code']}_三年斜率.csv", encoding="utf-8-sig")
        df["date"] = pd.to_datetime(df["date"].astype(str), format="%Y%m%d")
        df["ret"] = df["close"].pct_change()
        df["label"] = m["label"]
        df["code"] = m["code"]
        for n in (5, 10, 20, 30):
            df[f"a{n}_d"] = df[f"a{n}"].diff()
        for n in (1, 3, 5, 10):
            df[f"fwd{n}"] = df["close"].shift(-n) / df["close"] - 1
        dfs[m["code"]] = df.reset_index(drop=True)
    return dfs


# ══════════ 买入组件（向量化） ══════════
def c1_a10_pos(d):  return d["a10"] > 0
def c2_a20_grow(d):
    return (d["a20"] > 0) | ((d["a20"] > d["a20"].shift(3)) & (d["a20"] > d["a20"].shift(5)))
def c3_a5_recover(d):
    # 近5日整体净跌（5日前起点 > 昨日）且今日回升
    return (d["a5"].shift(5) > d["a5"].shift(1)) & (d["a5"] > d["a5"].shift(1))
def c4_yang(d):  return d["close"] > d["open"]
def c5_r2(d):
    """20日对数线性回归 R²（无权重简化版，阈值0.4）"""
    def _r2(s):
        if len(s) < 20 or s.iloc[0] <= 0:
            return np.nan
        y = np.log(s.values.astype(float))
        x = np.arange(len(y))
        b = np.polyfit(x, y, 1)
        pred = np.polyval(b, x)
        ss_res = np.sum((y - pred) ** 2)
        ss_tot = np.sum((y - y.mean()) ** 2)
        return 1 - ss_res / ss_tot if ss_tot > 0 else np.nan
    return d["close"].rolling(20).apply(_r2, raw=False) >= 0.4

BUY_MODS = {
    "B0 三件套(C1C2C3)": lambda d: c1_a10_pos(d) & c2_a20_grow(d) & c3_a5_recover(d),
    "B1 +收阳(C4)":      lambda d: c1_a10_pos(d) & c2_a20_grow(d) & c3_a5_recover(d) & c4_yang(d),
    "B2 +R²(C5)":        lambda d: c1_a10_pos(d) & c2_a20_grow(d) & c3_a5_recover(d) & c5_r2(d),
    "B3 全五件":          lambda d: c1_a10_pos(d) & c2_a20_grow(d) & c3_a5_recover(d) & c4_yang(d) & c5_r2(d),
    "B4 宽松(仅C1C2)":    lambda d: c1_a10_pos(d) & c2_a20_grow(d),
}


def atr_series(d, period=14):
    hl = d["high"] - d["low"]
    hc = (d["high"] - d["close"].shift(1)).abs()
    lc = (d["low"] - d["close"].shift(1)).abs()
    tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def simulate(df, buy_cond, sell_mods, atr, atr_k=2.0, atr_trail=0.06):
    """状态机：买入=信号日次日收盘；卖出=触发当日收盘。返回(收益, 交易次数)。
    卖出规则库：S0条件消失 / S1暴涨 / S2滞涨 / S3衰减 / S4止盈 / S5ATR / S6时间
                + 我的：D2加速(<-20°) / T4移动止盈(回落20°) / D1斜率(<-30°)
    S5 ATR 止损参数：stop = max(highest - atr_k*ATR, highest*(1-atr_trail))"""
    pos = 0.0
    cash_mult = 1.0
    n_trades = 0
    buy_idx = -1
    highest = 0.0
    peak_a5 = -999.0
    for i in range(len(df)):
        if pos == 0.0:
            if i > 0 and buy_cond.iloc[i - 1] and not np.isnan(df["close"].iloc[i]):
                pos = df["close"].iloc[i]
                cash_mult *= 1.0  # 用持仓价折算，卖出时结算
                buy_idx = i
                highest = df["close"].iloc[i]
                peak_a5 = df["a5"].iloc[i]
                n_trades += 1
        else:
            p = df["close"].iloc[i]
            gain = p / pos - 1
            days = i - buy_idx
            a5 = df["a5"].iloc[i]
            # 卖出判定（当日数据触发 → 当日收盘卖出）
            sell = False
            for s in sell_mods:
                if s == "S0_cond":
                    sell = sell or bool(df["a10"].iloc[i] <= 0 or df["a20"].iloc[i] <= 0)
                elif s == "S1_surge":
                    sell = sell or bool(df["ret"].iloc[i] >= 0.07)
                elif s == "S2_stag":
                    sell = sell or bool(a5 > 45 and df["ret"].iloc[i] <= 0.003)
                elif s == "S3_decay":
                    sell = sell or bool(days <= 3 and a5 < df["a5"].iloc[i - 1]
                                        and df["a5"].iloc[i - 1] < df["a5"].iloc[i - 2])
                elif s == "S4_profit":
                    sell = sell or bool(gain >= 0.30)
                elif s == "S5_atr":
                    stop = max(highest - atr_k * atr.iloc[i], highest * (1 - atr_trail)) if not np.isnan(atr.iloc[i]) else 0
                    sell = sell or bool(p <= stop)
                elif s == "S6_stale":
                    sell = sell or bool(days >= 5 and gain <= 0)
                elif s == "D2_crash":
                    sell = sell or bool(df["a5_d"].iloc[i] < -20)
                elif s == "T4_trail":
                    sell = sell or bool(a5 < peak_a5 - 20)
                elif s == "D1_slope":
                    sell = sell or bool(a5 < -30)
            if sell:
                cash_mult *= (1 + gain)
                pos = 0.0
            else:
                highest = max(highest, p)
                peak_a5 = max(peak_a5, a5)
    if pos != 0.0:  # 期末强平
        cash_mult *= (df["close"].iloc[-1] / pos)
    return cash_mult - 1, n_trades


def main():
    dfs = load_all()
    atrs = {c: atr_series(df) for c, df in dfs.items()}

    # ── 测试1：买入组件单独做信号 ──
    print("=" * 100)
    print("测试1：买入组件单独信号 → 未来收益（事件研究）")
    print("=" * 100)
    print(f"{'组件':<22}{'信号数':>6}{'fwd3':>9}{'fwd5':>9}{'fwd10':>9}")
    comps = [("C1 A10>0", c1_a10_pos), ("C2 A20增长", c2_a20_grow),
             ("C3 A5企稳", c3_a5_recover), ("C4 收阳", c4_yang), ("C5 R²≥0.4", c5_r2)]
    for name, fn in comps:
        sigs = pd.concat([df[fn(df)] for df in dfs.values()])
        print(f"{name:<22}{len(sigs):>6}"
              f"{sigs['fwd3'].mean()*100:>+8.2f}%{sigs['fwd5'].mean()*100:>+8.2f}%"
              f"{sigs['fwd10'].mean()*100:>+8.2f}%")

    # ── 测试2：买入组合变体 × 卖出(基础/全卖) ──
    print("\n" + "=" * 100)
    print("测试2：买入组合变体 × 卖出(S0基础 / S7全套) — 42只平均")
    print("=" * 100)
    sell_sets = {"S0基础": ["S0_cond"],
                 "S7全套": ["S0_cond", "S1_surge", "S2_stag", "S3_decay",
                            "S4_profit", "S5_atr", "S6_stale"]}
    print(f"{'买入组合':<20}{'卖出':<8}{'平均':>9}{'胜42只':>7}{'交易次':>7}")
    for bname, bfn in BUY_MODS.items():
        for sname, smods in sell_sets.items():
            rets, trades = [], []
            for c, df in dfs.items():
                r, n = simulate(df, bfn(df), smods, atrs[c])
                rets.append(r)
                trades.append(n)
            print(f"{bname:<20}{sname:<8}{np.mean(rets)*100:>+8.2f}%"
                  f"{int(np.sum(np.array(rets) > 0)):>5}/42{int(np.mean(trades)):>7}")

    # ── 测试3：全买入 × 卖出组件逐项叠加 ──
    print("\n" + "=" * 100)
    print("测试3：买入B3全五件 × 卖出组件逐项叠加（找最优卖出组合）")
    print("=" * 100)
    mods_orders = [("S0基础", ["S0_cond"]), ("+S1暴涨", ["S0_cond", "S1_surge"]),
                   ("+S2滞涨", ["S0_cond", "S2_stag"]), ("+S3衰减", ["S0_cond", "S3_decay"]),
                   ("+S4止盈", ["S0_cond", "S4_profit"]), ("+S5ATR", ["S0_cond", "S5_atr"]),
                   ("+S6时间", ["S0_cond", "S6_stale"]), ("全卖", ["S0_cond", "S1_surge", "S2_stag",
                       "S3_decay", "S4_profit", "S5_atr", "S6_stale"])]
    rows = []
    for sname, smods in mods_orders:
        rets, trades = [], []
        for c, df in dfs.items():
            r, n = simulate(df, BUY_MODS["B3 全五件"](df), smods, atrs[c])
            rets.append(r)
            trades.append(n)
        rows.append({"卖出": sname, "平均": np.mean(rets), "胜": int(np.sum(np.array(rets) > 0)),
                     "交易次": int(np.mean(trades))})
        print(f"{sname:<10} 平均 {np.mean(rets)*100:+.2f}%  胜 {int(np.sum(np.array(rets)>0))}/42  "
              f"平均交易 {int(np.mean(trades))} 次")
    print("\n全卖出组合 每只明细:")
    best = rows[-1]["卖出"]
    bm = ["S0_cond", "S1_surge", "S2_stag", "S3_decay", "S4_profit", "S5_atr", "S6_stale"]
    for c, df in dfs.items():
        r, n = simulate(df, BUY_MODS["B3 全五件"](df), bm, atrs[c])
        bh = df["close"].iloc[-1] / df["close"].iloc[0] - 1
        print(f"  {c} {df['label'].iloc[0]:<14} 咕咕嘎嘎全打 {r*100:+8.2f}%  买入持有 {bh*100:+8.2f}%  "
              f"{'✓' if r > bh else '✗'} {n}次")


if __name__ == "__main__":
    main()
