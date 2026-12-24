# -*- coding: utf-8 -*-
"""
市场阶段分裂 × 性格 × 打法 三维分析 — 三年牛熊震荡分段 + 5 性格组 + 16 打法网格。

阶段划分：510300 沪深300 A20（MA20斜率角度）牛>+5° / 熊<-5° / 震荡，短段<12天并入。
网格：状态(牛/熊/震) × 性格(5组) → 格内填最优打法 + 平均段内收益 + 超额。
口径：全序列信号、次日生效、段内收益连乘、无费用。

用法：unset http_proxy https_proxy all_proxy && cd 斜率研究 && PYTHONIOENCODING=utf-8 ../../backend/.venv/Scripts/python market_segments.py
"""

from pathlib import Path
import pandas as pd
import numpy as np

from analyze_strategies import load_all, GROUPS
from trade_metrics import make_pos

HERE = Path(__file__).resolve().parent
THRESH = 5.0      # ±5° 牛熊分界
MIN_DAYS = 12     # 短段并入阈值
NAMES = ["T1基础锁仓", "T2锁仓+减半", "T3锁仓+加仓", "T4移动止盈", "T5排列锁仓",
         "T6斜率通道", "T7分级仓位", "B2零轴回踩", "B3金叉确认", "H1超跌反弹",
         "H3斜率网格", "D1斜率止损", "D2加速止损", "D3顶背离减仓", "F1锁仓+量能",
         "宽松C1C2×S0"]
GROUP_NAMES = list(GROUPS.keys())


def grp(lbl):
    for g, kws in GROUPS.items():
        if any(k in lbl for k in kws):
            return g
    return "?"


def build_segments(df, thresh=THRESH, min_days=MIN_DAYS):
    a20 = df["a20"].values
    states = np.where(a20 > thresh, "牛", np.where(a20 < -thresh, "熊", "震"))
    bounds = [0]
    for i in range(1, len(states)):
        if states[i] != states[i - 1]:
            bounds.append(i)
    bounds.append(len(states))
    segs = [(bounds[i], bounds[i + 1], states[bounds[i]]) for i in range(len(bounds) - 1)]
    changed = True
    while changed:
        changed = False
        for i, (s, e, st) in enumerate(segs):
            if e - s >= min_days or len(segs) == 1:
                continue
            cand = []
            if i > 0:
                cand.append((i - 1, abs(np.mean(a20[segs[i - 1][0]:segs[i - 1][1]]) - np.mean(a20[s:e]))))
            if i < len(segs) - 1:
                cand.append((i + 1, abs(np.mean(a20[segs[i + 1][0]:segs[i + 1][1]]) - np.mean(a20[s:e]))))
            j = min(cand, key=lambda x: x[1])[0]
            lo, hi = min(s, segs[j][0]), max(e, segs[j][1])
            segs[i] = (lo, hi, states[s] if i < j else states[e - 1])
            del segs[j if j > i else i]
            changed = True
            break
    return segs


def seg_returns(d, pos, s, e):
    r = d["ret"].fillna(0).values * pos.fillna(0).values
    return float((1 + r[s:e]).prod()) - 1


def main():
    mkt = pd.read_csv(HERE / "宽基" / "510300_三年斜率.csv", encoding="utf-8-sig")
    mkt["date"] = pd.to_datetime(mkt["date"].astype(str), format="%Y%m%d")
    segs = build_segments(mkt)

    dfs = load_all()
    for c, d in dfs.items():
        d["group"] = grp(d["label"].iloc[0])

    # 预计算每只每段每打法收益
    # seg_data[seg_idx][code][name] = 段内收益
    seg_data = []
    for s, e, st in segs:
        cell = {}
        for c, d in dfs.items():
            cell[c] = {"买入持有": float(d["close"].values[e] / d["close"].values[s] - 1)}
            for name in NAMES:
                pos = make_pos(d, name).shift(1).fillna(0)
                cell[c][name] = seg_returns(d, pos, s, e)
        seg_data.append(cell)

    # ── 1. 阶段表 ──
    print("=" * 100)
    print(f"市场阶段分裂（沪深300 A20：牛>+{THRESH}° / 熊<-{THRESH}° / 震荡，短段<{MIN_DAYS}天并入）共 {len(segs)} 段")
    print("=" * 100)
    for i, (s, e, st) in enumerate(segs):
        c = mkt["close"].values[s:e + 1]
        ret = c[-1] / c[0] - 1
        dd = float((c / np.maximum.accumulate(c) - 1).min())
        avg = float(np.mean(mkt["a20"].values[s:e]))
        print(f"  {i:>2} {st}  {mkt['date'].iloc[s].strftime('%Y-%m-%d')} ~ "
              f"{mkt['date'].iloc[e-1].strftime('%Y-%m-%d')}  {e-s:>3}天  "
              f"沪深300 {ret*100:+6.1f}%  回撤 {dd*100:+.1f}%  平均A20 {avg:+.1f}°")

    # ── 2. 状态×性格×打法 网格 ──
    # 汇总：对每个状态，收集该状态所有段；对 (状态,组,打法) 取 42 只该组平均的段平均
    states = ["牛", "熊", "震"]
    grid = {}  # (st, g) -> {打法: 平均段收益}
    bh = {}    # (st, g) -> 买入持有
    for st in states:
        idxs = [i for i, (_, _, s2) in enumerate(segs) if s2 == st]
        for g in GROUP_NAMES:
            codes = [c for c, d in dfs.items() if d["group"].iloc[0] == g]
            if not codes:
                continue
            acc = {n: [] for n in ["买入持有"] + NAMES}
            for i in idxs:
                for n in acc:
                    acc[n].append(np.mean([seg_data[i][c][n] for c in codes]))
            grid[(st, g)] = {n: float(np.mean(v)) for n, v in acc.items()}
            bh[(st, g)] = grid[(st, g)]["买入持有"]

    print("\n" + "=" * 110)
    print(f"网格：市场状态 × 性格 → 最优打法（平均段内收益，括号=超额 vs 同格买入持有；"
          f"段数：牛{sum(1 for s in segs if s[2]=='牛')} 熊{sum(1 for s in segs if s[2]=='熊')} "
          f"震{sum(1 for s in segs if s[2]=='震')}）")
    print("=" * 110)
    hdr = f"  {'性格':<6}{'':>4}" + "".join(f"{st:>34}" for st in states)
    print(hdr)
    best_global = {}
    for g in GROUP_NAMES:
        line = f"  {g:<6}  "
        for st in states:
            if (st, g) not in grid:
                line += f"{'':>34}"
                continue
            cell = grid[(st, g)]
            best = max(NAMES, key=cell.get)
            exc = cell[best] - bh[(st, g)]
            line += f" {best} {cell[best]*100:+6.1f}% ({exc*100:+.1f})"
            best_global[(st, g)] = (best, cell[best], exc, bh[(st, g)])
        print(line)

    # ── 3. 完整表：状态×性格 × 16 打法 ──
    print("\n" + "=" * 110)
    print("完整网格：状态 × 性格 × 打法（平均段内收益 %，★=该格最优）")
    print("=" * 110)
    print(f"  {'性格':<6}  {'' :>4}" + "".join(f"{st:>8}" for st in states) + "  打法")
    for g in GROUP_NAMES:
        for name in NAMES:
            parts = []
            for st in states:
                if (st, g) not in grid:
                    parts.append("")
                    continue
                v = grid[(st, g)][name] * 100
                mark = "★" if best_global[(st, g)][0] == name else " "
                parts.append(f"{v:+7.1f}{mark}")
            print(f"  {g:<6}  {name:<12}" + "".join(f"{p:>9}" for p in parts))
        print()

    # ── 4. 状态内超额排名（全部组打法）──
    print("=" * 110)
    print("每状态内各格超额排名（打法 vs 同格买入持有，%）：")
    print("=" * 110)
    rows = []
    for (st, g), (best, v, exc, b) in best_global.items():
        rows.append({"状态": st, "性格": g, "最优打法": best, "段均收益": v,
                     "超额": exc, "买入持有": b})
    rank = pd.DataFrame(rows).sort_values("超额", ascending=False)
    print(rank.round(4).to_string(index=False))

    # 保存
    with open(HERE / "大池子_市场阶段分裂.txt", "w", encoding="utf-8") as f:
        f.write("市场阶段分裂：\n")
        for i, (s, e, st) in enumerate(segs):
            c = mkt["close"].values[s:e + 1]
            ret = c[-1] / c[0] - 1
            avg = float(np.mean(mkt["a20"].values[s:e]))
            f.write(f"{i:>2} {st} {mkt['date'].iloc[s].strftime('%Y-%m-%d')}~"
                    f"{mkt['date'].iloc[e-1].strftime('%Y-%m-%d')} {e-s}天 "
                    f"沪深300 {ret*100:+.1f}% 平均A20 {avg:+.1f}°\n")
        f.write("\n最优网格：\n")
        for g in GROUP_NAMES:
            for st in states:
                if (st, g) in best_global:
                    b, v, exc, bhv = best_global[(st, g)]
                    f.write(f"{st}×{g}: {b} {v*100:+.1f}% 超额{exc*100:+.1f}% "
                            f"(买入持有{bhv*100:+.1f}%)\n")
    print(f"\n已保存 大池子_市场阶段分裂.txt")


if __name__ == "__main__":
    main()
