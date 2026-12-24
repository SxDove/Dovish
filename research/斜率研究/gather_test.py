# -*- coding: utf-8 -*-
"""
粘合度突破策略回测 — 42 只 ETF 三年样本。

粘合度 spread = max(A5,A10,A20,A30) - min(...)，<10° 视为高粘合（变盘酝酿）。

V1 粘合直买:     spread<10 买入，spread>20 或趋势消失 卖出
V2 突破确认:     近5日粘合过 + 金叉(A5上穿A10且A5>0) 买入，死叉 或 趋势消失 卖出
V3 赌方向:       spread<10 买入，向下突破(死叉A5<0) 卖出，向上突破则持有到趋势结束
V4 确认+风控:    V2 买入 + ATR 移动止损 + D2 加速止损（融合策略卖出端）
口径: 信号日次日收盘买入，触发当日收盘卖出，无费用。
"""

from pathlib import Path
import pandas as pd
import numpy as np
from analyze_bias_cross import load_all, add_cross, group_of, GROUPS
from gugu3_test import atr_series

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 260)


def prep(df):
    df = add_cross(df)
    df["spread"] = df[["a5", "a10", "a20", "a30"]].max(axis=1) - df[["a5", "a10", "a20", "a30"]].min(axis=1)
    df["gather5"] = df["spread"].rolling(5, min_periods=1).min() < 10  # 近5日粘合过
    df["a5_d"] = df["a5"].diff()
    return df


def sim(df, buy, sell, atr=None, use_atr=False, use_d2=False):
    pos = 0.0
    mult = 1.0
    n = 0
    highest = 0.0
    for i in range(len(df)):
        if pos == 0.0:
            if i > 0 and buy.iloc[i - 1] and not np.isnan(df["close"].iloc[i]):
                pos = df["close"].iloc[i]
                highest = pos
                n += 1
        else:
            p = df["close"].iloc[i]
            gain = p / pos - 1
            sell_now = bool(sell.iloc[i])
            if use_atr and atr is not None and not np.isnan(atr.iloc[i]):
                stop = max(highest - 2 * atr.iloc[i], highest * 0.94)
                sell_now = sell_now or bool(p <= stop)
            if use_d2:
                sell_now = sell_now or bool(df["a5_d"].iloc[i] < -20)
            if sell_now:
                mult *= (1 + gain)
                pos = 0.0
            else:
                highest = max(highest, p)
    if pos != 0.0:
        mult *= df["close"].iloc[-1] / pos
    return mult - 1, n


def main():
    dfs = {c: prep(load_all()[c]) for c in sorted(load_all().keys())}
    codes = sorted(dfs.keys())
    atrs = {c: atr_series(dfs[c]) for c in codes}
    bh = {c: dfs[c]["close"].iloc[-1] / dfs[c]["close"].iloc[0] - 1 for c in codes}

    # 每个策略：buy/sell 列构造
    def v1(df):
        return (df["spread"] < 10,
                (df["spread"] > 20) | (df["a10"] <= 0) | (df["a20"] <= 0), False, False)
    def v2(df):
        buy = df["x_a5a10_gold"] & (df["a5"] > 0) & df["gather5"]
        sell = df["x_a5a10_dead"] | (df["a10"] <= 0) | (df["a20"] <= 0)
        return buy, sell, False, False
    def v3(df):
        buy = df["spread"] < 10
        sell = (df["x_a5a10_dead"] & (df["a5"] < 0)) | (df["spread"] > 40) | (df["a10"] <= 0)
        return buy, sell, False, False
    def v4(df):
        buy = df["x_a5a10_gold"] & (df["a5"] > 0) & df["gather5"]
        sell = df["x_a5a10_dead"] | (df["a10"] <= 0) | (df["a20"] <= 0)
        return buy, sell, True, True

    STRATS = {"V1粘合直买": v1, "V2突破确认": v2, "V3赌方向": v3, "V4确认+ATR/D2": v4}

    print("=" * 110)
    print(f"粘合度突破策略：42 只平均 vs 买入持有 {np.mean(list(bh.values()))*100:+.2f}%")
    print("=" * 110)
    results = {}
    for name, fn in STRATS.items():
        rets, trades = [], []
        for c in codes:
            buy, sell, ua, ud = fn(dfs[c])
            r, n = sim(dfs[c], buy, sell, atrs[c], ua, ud)
            rets.append(r)
            trades.append(n)
        results[name] = rets
        print(f"  {name:<14} 平均 {np.mean(rets)*100:+8.2f}%  胜 {int(np.sum(np.array(rets)>0))}/42  "
              f"超额 {(np.mean(rets)-np.mean(list(bh.values())))*100:+7.2f}%  交易 {int(np.mean(trades))}次")

    # 按性格组
    print("\n按性格组平均（组内买入持有）:")
    for name in STRATS:
        line = f"  {name:<14}: "
        for g in GROUPS:
            members = [c for c in codes if group_of(dfs[c]["label"].iloc[0]) == g]
            gr = np.mean([results[name][codes.index(c)] for c in members]) * 100
            gbh = np.mean([bh[c] for c in members]) * 100
            line += f"{g} {gr:+.1f}%(持有{gbh:+.1f}%) "
        print(line)

    # 防守稳健组重点（粘合=买点的性格）
    print("\n防守稳健组（黄金/电力）每只明细:")
    for name in STRATS:
        for c in codes:
            if group_of(dfs[c]["label"].iloc[0]) != "防守稳健":
                continue
            r, n = sim(dfs[c], *STRATS[name](dfs[c])[:2], atrs[c], *STRATS[name](dfs[c])[2:])
            print(f"  {name:<14} {c} {dfs[c]['label'].iloc[0]:<8} {r*100:+7.2f}% (持有 {bh[c]*100:+7.2f}%) {n}次")
        print()

    # 每只明细（最优策略 V4 或 V2）
    best_name = max(results, key=lambda k: np.mean(results[k]))
    print(f"最优 {best_name} 每只明细:")
    for c in codes:
        buy, sell, ua, ud = STRATS[best_name](dfs[c])
        r, n = sim(dfs[c], buy, sell, atrs[c], ua, ud)
        mark = "✓" if r > bh[c] else "✗"
        print(f"  {c} {dfs[c]['label'].iloc[0]:<10} {r*100:+8.2f}% (持有 {bh[c]*100:+8.2f}%) {mark} {n}次")


if __name__ == "__main__":
    main()
