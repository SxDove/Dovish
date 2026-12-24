# -*- coding: utf-8 -*-
"""
咕咕嘎嘎3.0拆分 × 自有打法 自由组合网格测试。

开仓信号（状态机：信号日次日收盘买入）：
  咕咕嘎嘎4档: 宽松C1C2 / 三件套C1C2C3 / 四件+收阳 / 全五件C1C2C3C4C5
  自有4种:     T5排列 / B2零轴回踩 / B3金叉 / H1超跌
离场规则（触发当日收盘卖出，除咕咕原版外均带 S0 保底）：
  咕咕嘎嘎: S1暴涨7% / S2滞涨45° / S3三日衰减 / S4止盈30% / S5ATR止损 / S6时间5日
  自有:     D2加速止损 / T4移动止盈 / D1斜率止损
  组合:     仅保底S0 / 咕咕原版S1-S6 / 全家桶
网格 = 8 × 12 = 96 组合 × 42 只。无费用、样本内。
"""

from pathlib import Path
import pandas as pd
import numpy as np
from gugu3_test import load_all, atr_series, simulate, GROUPS
from gugu3_test import c1_a10_pos, c2_a20_grow, c3_a5_recover, c4_yang, c5_r2

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 260)
pd.set_option("display.max_columns", 40)

# ═══════ 开仓信号库 ═══════
ENTRIES = {
    "咕-宽松C1C2": lambda d: c1_a10_pos(d) & c2_a20_grow(d),
    "咕-三件套":    lambda d: c1_a10_pos(d) & c2_a20_grow(d) & c3_a5_recover(d),
    "咕-四件+阳":   lambda d: c1_a10_pos(d) & c2_a20_grow(d) & c3_a5_recover(d) & c4_yang(d),
    "咕-全五件":    lambda d: c1_a10_pos(d) & c2_a20_grow(d) & c3_a5_recover(d) & c4_yang(d) & c5_r2(d),
    "我-T5排列":    lambda d: (d["a5"] > d["a10"]) & (d["a10"] > d["a20"]) & (d["a20"] > d["a30"]),
    "我-B2零轴":    lambda d: (d["a5"] > 0) & (d["a5"].shift(1) <= 0) & (d["a10"] > 0),
    "我-B3金叉":    lambda d: (d["a5"] > d["a10"]) & (d["a5"].shift(1) <= d["a10"].shift(1)) & (d["a20"] > 0),
    "我-H1超跌":    lambda d: (d["a5"] < -45) & (d["a20"] > 0),
}

# ═══════ 离场规则库 ═══════
EXITS = {
    "仅保底S0":      ["S0_cond"],
    "+S1暴涨7%":     ["S0_cond", "S1_surge"],
    "+S2滞涨45°":    ["S0_cond", "S2_stag"],
    "+S3三日衰减":   ["S0_cond", "S3_decay"],
    "+S4止盈30%":    ["S0_cond", "S4_profit"],
    "+S5ATR止损":    ["S0_cond", "S5_atr"],
    "+S6时间5日":    ["S0_cond", "S6_stale"],
    "+D2加速止损":   ["S0_cond", "D2_crash"],
    "+T4移动止盈":   ["S0_cond", "T4_trail"],
    "+D1斜率止损":   ["S0_cond", "D1_slope"],
    "咕咕原版S1-S6": ["S1_surge", "S2_stag", "S3_decay", "S4_profit", "S5_atr", "S6_stale"],
    "全家桶":        ["S0_cond", "S1_surge", "S2_stag", "S3_decay", "S4_profit",
                      "S5_atr", "S6_stale", "D2_crash", "T4_trail", "D1_slope"],
}

BASELINE = ("咕-全五件", "咕咕原版S1-S6")  # 咕咕嘎嘎 3.0 原版 = 基准


def run_grid(dfs, atrs):
    """返回 {(entry, exit): (42只收益list)}，按 sorted(code) 顺序对齐"""
    codes = sorted(dfs.keys())
    res = {}
    for e_name, e_fn in ENTRIES.items():
        conds = {c: e_fn(df) for c, df in dfs.items()}
        for x_name, x_mods in EXITS.items():
            rets = []
            for c in codes:
                r, _ = simulate(dfs[c], conds[c], x_mods, atrs[c])
                rets.append(r)
            res[(e_name, x_name)] = rets
    return res


def grp(lbl):
    for g, kws in GROUPS.items():
        if any(k in lbl for k in kws):
            return g
    return "?"


def main():
    dfs = load_all()
    atrs = {c: atr_series(df) for c, df in dfs.items()}
    codes = sorted(dfs.keys())
    res = run_grid(dfs, atrs)

    # ── 网格矩阵 ──
    avg = pd.DataFrame(np.nan, index=list(EXITS), columns=list(ENTRIES))
    win = pd.DataFrame(0, index=list(EXITS), columns=list(ENTRIES))
    for (e, x), rets in res.items():
        avg.loc[x, e] = np.mean(rets) * 100
        win.loc[x, e] = int(np.sum(np.array(rets) > 0))
    print("=" * 130)
    print(f"自由组合网格：8 开仓 × 12 离场 = {len(res)} 组合 × 42 只 — 平均收益%")
    print("=" * 130)
    print(avg.round(2).to_string())
    print("\n胜率（42 只中收益>0 只数）:")
    print(win.to_string())

    bh = {c: dfs[c]["close"].iloc[-1] / dfs[c]["close"].iloc[0] - 1 for c in codes}
    print(f"\n基准：买入持有平均 {np.mean(list(bh.values()))*100:+.2f}%")

    # ── 排序 ──
    ranked = sorted(res.items(), key=lambda kv: -np.mean(kv[1]))
    print("\n" + "=" * 130)
    print("全部 96 组合排名（平均收益% / 胜42只 / vs买入持有）")
    print("=" * 130)
    for i, ((e, x), rets) in enumerate(ranked):
        flag = " *咕咕原版" if (e, x) == BASELINE else ""
        print(f"{i+1:>3}. {e:<9}×{x:<10} 平均 {np.mean(rets)*100:+7.2f}%  "
              f"胜 {int(np.sum(np.array(rets)>0))}/42  超额 "
              f"{(np.mean(rets)-np.mean(list(bh.values())))*100:+7.2f}%{flag}")

    # ── Top6 每只明细 ──
    print("\n" + "=" * 130)
    print("Top 6 组合 每只明细（vs 买入持有）")
    print("=" * 130)
    for i, ((e, x), rets) in enumerate(ranked[:6]):
        print(f"\n#{i+1} {e} × {x}")
        for j, c in enumerate(codes):
            r = rets[j]
            mark = "✓" if r > bh[c] else "✗"
            print(f"  {c} {dfs[c]['label'].iloc[0]:<8} {r*100:+7.2f}%  (持有 {bh[c]*100:+7.2f}%) {mark}")

    # ── 性格组视角 Top6 ──
    print("\n" + "=" * 130)
    print("Top 6 组合 按性格组平均（组内买入持有）")
    print("=" * 130)
    gidx = {c: grp(dfs[c]["label"].iloc[0]) for c in codes}
    for i, ((e, x), rets) in enumerate(ranked[:6]):
        line = f"#{i+1} {e}×{x}: "
        for g in GROUPS:
            members = [c for c in codes if gidx[c] == g]
            gret = np.mean([rets[codes.index(c)] for c in members]) * 100
            gbh = np.mean([bh[c] for c in members]) * 100
            line += f"{g} {gret:+.1f}%(持有{gbh:+.1f}%) "
        print(line)

    # ── 每开仓最优离场 / 每离场最优开仓 ──
    print("\n" + "=" * 130)
    print("横向：每个开仓信号的最优离场 ／ 纵向：每个离场规则的最优开仓")
    print("=" * 130)
    for e in ENTRIES:
        best = max(EXITS, key=lambda x: np.mean(res[(e, x)]))
        bv = np.mean(res[(e, best)]) * 100
        print(f"  开仓 {e:<9} 最优离场 {best:<10} {bv:+6.2f}%")
    for x in EXITS:
        best = max(ENTRIES, key=lambda e: np.mean(res[(e, x)]))
        bv = np.mean(res[(best, x)]) * 100
        print(f"  离场 {x:<10} 最优开仓 {best:<9} {bv:+6.2f}%")


if __name__ == "__main__":
    main()
