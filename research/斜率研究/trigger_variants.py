# -*- coding: utf-8 -*-
"""
交易思路验证（用户清单）—— 在原打法（宽松C1C2 × S0+S1+ATR+D2）上叠加/替换测试。

思路 → 验证规则：
  ① 涨的都是出货      → 小止盈 S4_g10/g15（8%~15%就走，S4 30%已砍但小止盈没测过）
  ② 震荡翻红就走      → RED_WEAK（当日收红 且 A5<A10 短线弱 → 反抽离场）
  ③ 斜率背离          → T4_trail（持仓期 A5 从峰值回落>20° → 趋势减速离场）
  ④ 短线走坏看        → A5_neg（A5<0 离场）/ A5_dead（主线也死叉卖）
  ⑤ 趋势可以格局      → 去 ATR 止损只留 S0+D2（纯趋势格局）/ k=4.0 超宽
  ⑥ 短期走弱长期好触碰 → V6 买入：A20>0(长期强) & 短期弱(A10≤0 或 A5≤0)
                         & 触碰MA20收回(low≤MA20 & close>MA20)

口径：盘中（low 触发，与实盘一致），k=3.0 trail=0.08 cd=3（当前实盘参数），无费用。
样本：42只×3年，样本内探索。
"""

from pathlib import Path
import pandas as pd
import numpy as np
from gugu3_test import load_all, atr_series, c1_a10_pos, c2_a20_grow

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 260)


def simulate3(df, buy_cond, sell_mods, atr, atr_k=3.0, atr_trail=0.08,
              cooldown=3, intraday=True):
    """simulate2 扩展：新增 S4_g10/S4_g15/T4_trail/A5_neg/A5_dead/RED_WEAK 规则 + peak_a5 跟踪。
    返回 (收益, 交易次数, 平均持仓天数)"""
    pos = 0.0
    cash_mult = 1.0
    n_trades = 0
    buy_idx = -1
    highest = 0.0
    peak_a5 = -999.0
    sold_day = -999
    holds = []
    for i in range(len(df)):
        if pos == 0.0:
            if i > 0 and bool(buy_cond.iloc[i - 1]) and not np.isnan(df["close"].iloc[i]) \
                    and (i - sold_day > cooldown):
                pos = df["close"].iloc[i]
                buy_idx = i
                highest = df["high"].iloc[i]
                peak_a5 = df["a5"].iloc[i]
                n_trades += 1
        else:
            p = df["close"].iloc[i]
            gain = p / pos - 1
            days = i - buy_idx
            a5, a10 = df["a5"].iloc[i], df["a10"].iloc[i]
            sell = False
            for s in sell_mods:
                if s == "S0_cond":
                    sell = sell or bool(df["a10"].iloc[i] <= 0 or df["a20"].iloc[i] <= 0)
                elif s == "S1_surge":
                    sell = sell or bool(df["ret"].iloc[i] >= 0.07)
                elif s == "D2_crash":
                    sell = sell or bool(df["a5_d"].iloc[i] < -20)
                elif s == "S5_atr":
                    atr_v = atr.iloc[i]
                    stop = (max(highest - atr_k * atr_v, highest * (1 - atr_trail))
                            if not np.isnan(atr_v) else 0)
                    trig = (df["low"].iloc[i] <= stop) if intraday else (p <= stop)
                    sell = sell or bool(trig)
                elif s == "S4_g10":
                    sell = sell or bool(gain >= 0.10)
                elif s == "S4_g15":
                    sell = sell or bool(gain >= 0.15)
                elif s == "T4_trail":
                    sell = sell or bool(a5 < peak_a5 - 20)
                elif s == "A5_neg":
                    sell = sell or bool(a5 < 0)
                elif s == "A5_dead":
                    sell = sell or bool(a5 < a10)
                elif s == "RED_WEAK":
                    sell = sell or bool(df["ret"].iloc[i] > 0 and a5 < a10)
            if sell:
                cash_mult *= (1 + gain)
                holds.append(days)
                pos = 0.0
                sold_day = i
            else:
                highest = max(highest, df["high"].iloc[i])
                peak_a5 = max(peak_a5, a5)
    if pos != 0.0:
        cash_mult *= (df["close"].iloc[-1] / pos)
        holds.append(len(df) - 1 - buy_idx)
    avg_hold = np.mean(holds) if holds else 0
    return cash_mult - 1, n_trades, avg_hold


def v6_touch(d, a20_min=0.0, use_a10=True):
    """⑥ 触碰加速度买入：长期强(A20>a20_min) & 短期弱(A10≤0 或 A5≤0) & 回踩MA20收回"""
    short_weak = (d["a10"] <= 0) if use_a10 else (d["a5"] <= 0)
    touch = (d["low"] <= d["ma20"]) & (d["close"] > d["ma20"])
    return (d["a20"] > a20_min) & short_weak & touch


def main():
    dfs = load_all()
    for d in dfs.values():
        d["ma20"] = d["close"].rolling(20).mean()
    atrs = {c: atr_series(df) for c, df in dfs.items()}

    # V6 触碰事件 fwd 研究（fwd1/5/10 平均 vs 全样本基准）
    print("=" * 120)
    print("⑥ 触碰加速度事件研究（信号日次日 fwd 收益）")
    print("=" * 120)
    base = {k: pd.concat([d[f"fwd{k}"] for d in dfs.values()]).dropna().mean()
            for k in (1, 5, 10)}
    for name, fn in [("V6a 触碰:A20>0&A10≤0&收上MA20", lambda d: v6_touch(d)),
                     ("V6b 触碰:A20>3°&A5≤0&收上MA20", lambda d: v6_touch(d, 3.0, False))]:
        ev = pd.concat([d[fn(d)] for d in dfs.values()])
        f1, f5, f10 = ev["fwd1"].mean(), ev["fwd5"].mean(), ev["fwd10"].mean()
        print(f"{name:<32} 事件{len(ev):>4}  fwd1{f1*100:+7.2f}%"
              f" (超{(f1-base[1])*100:+.2f})  fwd5{f5*100:+7.2f}%"
              f" (超{(f5-base[5])*100:+.2f})  fwd10{f10*100:+7.2f}%"
              f" (超{(f10-base[10])*100:+.2f})  胜率{(ev['fwd5']>0).mean()*100:.0f}%")

    # 状态机矩阵
    print("\n" + "=" * 120)
    print("状态机验证（盘中口径 k3.0 t0.08 cd3，基准=宽松C1C2×S0+S1+D2+ATR）")
    print("=" * 120)
    base_buy = {c: c1_a10_pos(df) & c2_a20_grow(df) for c, df in dfs.items()}
    BASE = ["S0_cond", "S1_surge", "D2_crash", "S5_atr"]
    variants = [
        ("基准（当前实盘）",                base_buy, BASE),
        ("①涨的出货 +S4止盈10%",           base_buy, BASE + ["S4_g10"]),
        ("①涨的出货 +S4止盈15%",           base_buy, BASE + ["S4_g15"]),
        ("②震荡翻红就走 +RED_WEAK",        base_buy, BASE + ["RED_WEAK"]),
        ("③斜率背离 +T4(峰值回落20°)",     base_buy, BASE + ["T4_trail"]),
        ("④短线走坏 +A5<0卖",             base_buy, BASE + ["A5_neg"]),
        ("④短线走坏 +主线死叉卖",          base_buy, BASE + ["A5_dead"]),
        ("⑤趋势格局 去ATR只留S0+D2",       base_buy, ["S0_cond", "D2_crash"]),
        ("⑤超宽ATR k=4.0",               base_buy, ["S0_cond", "S1_surge", "D2_crash", "S5_atr"]),
        ("⑥触碰买入 V6a × 基准卖出",       {c: v6_touch(df) for c, df in dfs.items()}, BASE),
        ("⑥触碰买入 V6b × 基准卖出",       {c: v6_touch(df, 3.0, False) for c, df in dfs.items()}, BASE),
        ("⑥V6b买入 × 去ATR(趋势格局)",     {c: v6_touch(df, 3.0, False) for c, df in dfs.items()},
         ["S0_cond", "D2_crash"]),
    ]
    print(f"{'变体':<26}{'平均收益':>9}{'胜42只':>7}{'总交易':>7}{'均持仓天':>9}")
    for name, buys, mods in variants:
        rets, ntr, holds = [], [], []
        for c, df in dfs.items():
            k = 4.0 if "k=4.0" in name else 3.0
            r, n, h = simulate3(df, buys[c], mods, atrs[c], atr_k=k)
            rets.append(r); ntr.append(n); holds.append(h)
        print(f"{name:<26}{np.mean(rets)*100:>+8.2f}%"
              f"{int(np.sum(np.array(rets) > 0)):>5}/42"
              f"{int(np.sum(ntr)):>7}{np.mean(holds):>9.1f}")

    # 明细：最相关变体 vs 基准
    print("\n明细（基准 vs ①止盈10% vs ②翻红走 vs ⑥V6b×去ATR）：")
    print(f"{'code':<10}{'持有':>8}{'基准':>9}{'+S4_10':>9}{'+翻红':>9}{'V6b无ATR':>10}")
    for c, df in dfs.items():
        bh = df["close"].iloc[-1] / df["close"].iloc[0] - 1
        r0, *_ = simulate3(df, base_buy[c], BASE, atrs[c])
        r1, *_ = simulate3(df, base_buy[c], BASE + ["S4_g10"], atrs[c])
        r2, *_ = simulate3(df, base_buy[c], BASE + ["RED_WEAK"], atrs[c])
        r3, *_ = simulate3(df, v6_touch(df, 3.0, False), ["S0_cond", "D2_crash"], atrs[c])
        print(f"{c:<10}{bh*100:>+7.2f}%{r0*100:>+8.2f}%{r1*100:>+8.2f}%"
              f"{r2*100:>+8.2f}%{r3*100:>+9.2f}%")


if __name__ == "__main__":
    main()
