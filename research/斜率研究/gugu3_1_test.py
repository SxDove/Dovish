# -*- coding: utf-8 -*-
"""
咕咕嘎嘎3.1 分池策略验证 — 42 只 ETF 三年样本。

3.1 设计（关动态池，静态大池按性格分池，各配策略）：
  主线池(成长波动)  宽松C1C2 买入 × ATR+D2 卖出          —— 已验证 +18.2%，这里复核
  慢牛池(消费慢牛)  排列信号买入 × ATR+D2 卖出（新测）    —— 变体: 排列破坏即卖 / 温和金叉入场
  防守池(防守稳健)  粘合V3 买入 × ATR+D2 卖出（新测）     —— 对比无风控版 V3
  周期池(周期脉冲)  默认剔除
组合净值: 按 3.1 配额 主线2:慢牛1:防守1 加权合成，对比同权重买入持有。

口径: 信号日次日收盘买入，触发当日收盘卖出，无费用，样本内探索。
"""

from pathlib import Path
import pandas as pd
import numpy as np
from gugu3_test import load_all, atr_series, c1_a10_pos, c2_a20_grow, simulate, GROUPS
from analyze_bias_cross import add_cross
from gather_test import sim, prep

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 260)

POOLS = {"主线": "成长波动", "慢牛": "消费慢牛", "防守": "防守稳健", "周期": "周期脉冲"}
WEIGHTS = {"主线": 0.50, "慢牛": 0.25, "防守": 0.25}  # 2:1:1 配额


def pool_members(dfs, gname):
    return [c for c, df in dfs.items() if df["label"].iloc[0] in GROUPS[gname]]


def main():
    dfs = {c: add_cross(load_all()[c]) for c in sorted(load_all().keys())}
    dfs = {c: prep(df) for c, df in dfs.items()}  # prep 在 add_cross 基础上加 spread/a5_d
    codes = sorted(dfs.keys())
    atrs = {c: atr_series(dfs[c]) for c in codes}
    bh = {c: dfs[c]["close"].iloc[-1] / dfs[c]["close"].iloc[0] - 1 for c in codes}

    mains = pool_members(dfs, POOLS["主线"])
    slows = pool_members(dfs, POOLS["慢牛"])
    defs = pool_members(dfs, POOLS["防守"])
    print(f"池子划分: 主线{mains} 慢牛{slows} 防守{defs}  周期{pool_members(dfs, POOLS['周期'])}（剔除）")

    def stats(name, rets, n_trades, bh_avg):
        extra = f"  超额 {np.mean(rets)*100 - bh_avg*100:+.2f}%"
        print(f"  {name:<26} 平均 {np.mean(rets)*100:+8.2f}%  胜 {int(np.sum(np.array(rets)>0))}/{len(rets)}  "
              f"交易 {int(np.mean(n_trades)):>3}次{extra}")

    print("=" * 110)
    print("一、主线池（成长波动）: 宽松C1C2 买入 × 不同卖出组合")
    print("=" * 110)
    sell_sets = [("S0+ATR", ["S0_cond", "S5_atr"]), ("S0+ATR+D2", ["S0_cond", "S5_atr", "D2_crash"]),
                 ("S0+ATR+D2+S1", ["S0_cond", "S5_atr", "D2_crash", "S1_surge"])]
    for sname, smods in sell_sets:
        rets, ntr = [], []
        for c in mains:
            r, n = simulate(dfs[c], c1_a10_pos(dfs[c]) & c2_a20_grow(dfs[c]), smods, atrs[c])
            rets.append(r)
            ntr.append(n)
        stats(f"主线 宽松×{sname}", rets, ntr, np.mean([bh[c] for c in mains]))
    print(f"  主线买入持有 {np.mean([bh[c] for c in mains])*100:+.2f}%")

    print("\n" + "=" * 110)
    print("二、慢牛池（消费慢牛）: 新测 — 排列/温和金叉入场 × ATR+D2 卖出")
    print("=" * 110)
    print(f"  慢牛买入持有 {np.mean([bh[c] for c in slows])*100:+.2f}%")

    def align_buy(d):  # A5>A10>A20>A30 完美多头排列 + A10>0
        return (d["a5"] > d["a10"]) & (d["a10"] > d["a20"]) & (d["a20"] > d["a30"]) & (d["a10"] > 0)

    def mild_gold(d):  # A5上穿A10 且 交叉日 0°<A5<45°（度数过滤金叉）
        return d["x_a5a10_gold"] & (d["a5"] > 0) & (d["a5"] < 45)

    def s0_sell(d):
        return (d["a10"] <= 0) | (d["a20"] <= 0)

    variants = {
        "慢牛A 排列×S0+ATR+D2":     (align_buy, s0_sell),
        "慢牛B 排列×S0+ATR+D2+排列破": (align_buy, lambda d: s0_sell(d) | (d["a5"] < d["a10"])),
        "慢牛C 温和金叉×S0+ATR+D2":  (mild_gold, s0_sell),
        "慢牛D 温和金叉×S0+ATR+D2+死叉": (mild_gold, lambda d: s0_sell(d) | d["x_a5a10_dead"]),
    }
    best_slow = None
    for name, (bfn, sfn) in variants.items():
        rets, ntr = [], []
        for c in slows:
            r, n = sim(dfs[c], bfn(dfs[c]), sfn(dfs[c]), atrs[c], True, True)
            rets.append(r)
            ntr.append(n)
        stats(name, rets, ntr, np.mean([bh[c] for c in slows]))
        if best_slow is None or np.mean(rets) > best_slow[1]:
            best_slow = (name, np.mean(rets))
    print(f"  慢牛最优: {best_slow[0]} {best_slow[1]*100:+.2f}%")
    print("  慢牛明细:")
    for c in slows:
        print(f"    {c} {dfs[c]['label'].iloc[0]:<8} 持有 {bh[c]*100:+7.2f}%")

    print("\n" + "=" * 110)
    print("三、防守池（防守稳健）: 新测 — 粘合V3 × ATR+D2 风控版 vs 裸V3")
    print("=" * 110)
    print(f"  防守买入持有 {np.mean([bh[c] for c in defs])*100:+.2f}%")

    def v3_buy(d):
        return d["spread"] < 10

    def v3_sell(d):
        return (d["x_a5a10_dead"] & (d["a5"] < 0)) | (d["spread"] > 40) | (d["a10"] <= 0)

    for name, use_atr, use_d2 in [("防守A 裸V3(无风控)", False, False),
                                  ("防守B V3+ATR+D2", True, True)]:
        rets, ntr = [], []
        for c in defs:
            r, n = sim(dfs[c], v3_buy(dfs[c]), v3_sell(dfs[c]), atrs[c], use_atr, use_d2)
            rets.append(r)
            ntr.append(n)
        stats(name, rets, ntr, np.mean([bh[c] for c in defs]))
    print("  防守明细:")
    for c in defs:
        r, n = sim(dfs[c], v3_buy(dfs[c]), v3_sell(dfs[c]), atrs[c], True, True)
        print(f"    {c} {dfs[c]['label'].iloc[0]:<8} V3+ATR+D2 {r*100:+7.2f}%  持有 {bh[c]*100:+7.2f}%  {n}次")

    print("\n" + "=" * 110)
    print("四、3.1 组合净值: 主线2:慢牛1:防守1 配额加权 vs 买入持有")
    print("=" * 110)
    # 主线采用 宽松×S0+ATR+D2
    main_rets, slow_rets, def_rets = [], [], []
    for c in mains:
        r, _ = simulate(dfs[c], c1_a10_pos(dfs[c]) & c2_a20_grow(dfs[c]),
                        ["S0_cond", "S5_atr", "D2_crash"], atrs[c])
        main_rets.append(r)
    for c in slows:
        # 与实盘对齐：温和金叉×S0+死叉+ATR+D2（慢牛D 最优变体，非排列信号）
        r, _ = sim(dfs[c], mild_gold(dfs[c]), s0_sell(dfs[c]) | dfs[c]["x_a5a10_dead"],
                   atrs[c], True, True)
        slow_rets.append(r)
    for c in defs:
        r, _ = sim(dfs[c], v3_buy(dfs[c]), v3_sell(dfs[c]), atrs[c], True, True)
        def_rets.append(r)
    combo = (WEIGHTS["主线"] * np.mean(main_rets) + WEIGHTS["慢牛"] * np.mean(slow_rets)
             + WEIGHTS["防守"] * np.mean(def_rets))
    combo_bh = (WEIGHTS["主线"] * np.mean([bh[c] for c in mains])
                + WEIGHTS["慢牛"] * np.mean([bh[c] for c in slows])
                + WEIGHTS["防守"] * np.mean([bh[c] for c in defs]))
    print(f"  主线 {WEIGHTS['主线']*100:.0f}%: {np.mean(main_rets)*100:+7.2f}%")
    print(f"  慢牛 {WEIGHTS['慢牛']*100:.0f}%: {np.mean(slow_rets)*100:+7.2f}%")
    print(f"  防守 {WEIGHTS['防守']*100:.0f}%: {np.mean(def_rets)*100:+7.2f}%")
    print(f"  3.1组合 = {combo*100:+8.2f}%   vs   同权重持有 = {combo_bh*100:+8.2f}%   "
          f"超额 {combo*100-combo_bh*100:+.2f}%")


if __name__ == "__main__":
    main()
