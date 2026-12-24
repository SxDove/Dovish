# -*- coding: utf-8 -*-
"""
融合策略 ATR 参数扫描：宽松C1C2 买入 × ATR 止损 (k × trail)。

扫 k ∈ {1.5, 2.0, 2.5} × trail ∈ {4%, 6%, 8%} = 9 参数组合，
对比两个版本：纯 ATR / ATR + D2 双保险。基准：咕咕嘎嘎默认(k=2.0, trail=6%)、买入持有。
"""

from pathlib import Path
import pandas as pd
import numpy as np
from gugu3_test import load_all, atr_series, simulate, c1_a10_pos, c2_a20_grow, GROUPS

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 260)

K_GRID = [1.5, 2.0, 2.5]
TRAIL_GRID = [0.04, 0.06, 0.08]
ATR_MODS = ["S0_cond", "S5_atr"]
ATR_D2_MODS = ["S0_cond", "S5_atr", "D2_crash"]


def main():
    dfs = load_all()
    atrs = {c: atr_series(df) for c, df in dfs.items()}
    codes = sorted(dfs.keys())
    conds = {c: (c1_a10_pos(df) & c2_a20_grow(df)) for c, df in dfs.items()}

    bh = {c: dfs[c]["close"].iloc[-1] / dfs[c]["close"].iloc[0] - 1 for c in codes}
    print("=" * 110)
    print(f"ATR 参数扫描：宽松C1C2 买入 × 止损 max(最高-k×ATR, 最高×(1-trail))，42 只平均")
    print("=" * 110)
    print(f"{'k':>4} {'trail':>6} {'纯ATR':>9}{'胜':>5} | {'ATR+D2':>9}{'胜':>5}   基准: "
          f"买入持有 {np.mean(list(bh.values()))*100:+.2f}%")
    best = (None, -1e9)
    for k in K_GRID:
        for t in TRAIL_GRID:
            rets_a = []
            rets_d = []
            for c in codes:
                ra, _ = simulate(dfs[c], conds[c], ATR_MODS, atrs[c], atr_k=k, atr_trail=t)
                rd, _ = simulate(dfs[c], conds[c], ATR_D2_MODS, atrs[c], atr_k=k, atr_trail=t)
                rets_a.append(ra)
                rets_d.append(rd)
            ma = np.mean(rets_a)
            md = np.mean(rets_d)
            if ma > best[1]:
                best = ((k, t, "纯ATR"), ma)
            if md > best[1]:
                best = ((k, t, "ATR+D2"), md)
            print(f"{k:>4.1f} {t:>5.1%} {ma*100:+8.2f}% {int(np.sum(np.array(rets_a)>0)):>4}/42 | "
                  f"{md*100:+8.2f}% {int(np.sum(np.array(rets_d)>0)):>4}/42")

    print(f"\n🏆 最优参数: k={best[0][0]}, trail={best[0][1]:.0%}, 版本={best[0][2]}, "
          f"平均 {best[1]*100:+.2f}%")

    # 最优参数每只明细
    bk, bt, bv = best[0]
    mods = ATR_D2_MODS if bv == "ATR+D2" else ATR_MODS
    print(f"\n最优({bv}, k={bk}, trail={bt:.0%}) 每只明细:")
    for c in codes:
        r, n = simulate(dfs[c], conds[c], mods, atrs[c], atr_k=bk, atr_trail=bt)
        mark = "✓" if r > bh[c] else "✗"
        print(f"  {c} {dfs[c]['label'].iloc[0]:<10} {r*100:+8.2f}% (持有 {bh[c]*100:+8.2f}%) {mark} {n}次")


if __name__ == "__main__":
    main()
