# -*- coding: utf-8 -*-
"""
回撤控制进阶（2026-08-20 修复后）：三维交叉发现的回撤工具实测
  1. 底仓替换：α 分层中 43只等权底仓 → T1锁仓（+77%/−16.8%）/ V2粘合（+23.6%/−7.9%）
  2. 熊段因子替换：全池单强 → G2 超卖（熊市抄底，熊段多池 +23~39%）
  3. 极致防御组合扫描
用法：unset http_proxy https_proxy all_proxy && cd 斜率研究 && PYTHONIOENCODING=utf-8 ../../backend/.venv/Scripts/python dd_control2.py
"""
import numpy as np
import pandas as pd

from market_timing_pool import build_panel, load_market, sel_attr, max_dd
from dd_control import run_rot_dd

p, dfs = build_panel()
codes = sorted(set(c[:-4] for c in p.columns if c.endswith("_a10")))
market = load_market()
n = len(p)

# ── 预计算 ──
for c in codes:
    cl = p[f"{c}_close"]
    p[f"{c}_bias10"] = cl / cl.rolling(10).mean() - 1
    p[f"{c}_spread5"] = p[f"{c}_a5"].rolling(5).max() - p[f"{c}_a5"].rolling(5).min()


# ── 底仓逐日收益 ──
def bh_port(kind):
    port = np.zeros(n)
    hold = []
    days = {}
    for i in range(1, n):
        row0 = p.iloc[i - 1]
        row_m1 = p.iloc[i - 2] if i >= 2 else row0
        if kind == "等权":
            picks = codes
        elif kind == "T1锁仓":
            picks = [c for c in codes if not np.isnan(row0[f"{c}_a10"]) and row0[f"{c}_a10"] > 0
                     and not np.isnan(row0[f"{c}_a20"]) and row0[f"{c}_a20"] > 0]
        elif kind == "V2粘合":
            picks, nh = [], []
            for c in codes:
                if c in hold:
                    death = row0[f"{c}_a5"] < row0[f"{c}_a10"] and row_m1[f"{c}_a5"] >= row_m1[f"{c}_a10"]
                    if death or row0[f"{c}_a10"] <= 0:
                        continue
                    picks.append(c); nh.append(c)
                else:
                    if np.isnan(row0[f"{c}_spread5"]) or np.isnan(row0[f"{c}_a5"]) \
                            or np.isnan(row_m1[f"{c}_a5"]) or np.isnan(row0[f"{c}_a10"]):
                        continue
                    flat = row0[f"{c}_spread5"] < 10
                    gold = row0[f"{c}_a5"] > row0[f"{c}_a10"] and row_m1[f"{c}_a5"] <= row_m1[f"{c}_a10"]
                    if flat and gold and row0[f"{c}_a20"] > 0:
                        picks.append(c); nh.append(c)
            hold = nh
        elif kind == "G2超卖":
            picks, nh = [], []
            for c in codes:
                if c in hold:
                    days[c] = days.get(c, 0) + 1
                    if row0[f"{c}_bias10"] > -0.02 or days[c] >= 10:
                        del days[c]
                        continue
                    picks.append(c); nh.append(c)
                else:
                    if not np.isnan(row0[f"{c}_bias10"]) and row0[f"{c}_bias10"] < -0.05:
                        days[c] = 0
                        picks.append(c); nh.append(c)
            hold = nh
        vals = [p.iloc[i][f"{c}_ret"] for c in picks if not np.isnan(p.iloc[i][f"{c}_ret"])]
        port[i] = float(np.mean(vals)) if vals else 0.0
    return port


# ── 熊段变体切池（G2 超卖替代单强）──
def run_rot_bear_g2(trail=0.06, use_d2=True):
    from dd_control import conf_state, state_of_row, sel_topk
    all_days = list(p.index)
    seq = [state_of_row(market, d) for d in all_days]
    cs = pd.Series(conf_state(seq, 3), index=all_days)
    port = np.zeros(n)
    buy_ref = {}
    held = []
    skip = 0
    g2_days = {}
    for i in range(1, n):
        if skip > 0:
            skip -= 1
            held = []
            port[i] = 0.0
            continue
        trig = False
        if held:
            row1 = p.iloc[i]
            for c in held:
                if use_d2 and not np.isnan(row1[f"{c}_a5_d"]) and row1[f"{c}_a5_d"] < -20:
                    trig = True
                if trail and c in buy_ref and not np.isnan(row1[f"{c}_close"]) \
                        and row1[f"{c}_close"] <= buy_ref[c] * (1 - trail):
                    trig = True
        if trig:
            skip = 1
            held = []
            port[i] = 0.0
            continue
        st = cs.loc[p.index[i - 1]]
        row0 = p.iloc[i - 1]
        if st == "牛":
            picks = sel_attr(codes, row0, ["成长"], 3)
        elif st == "熊":
            picks, nh = [], []
            for c in codes:
                if c in held:
                    g2_days[c] = g2_days.get(c, 0) + 1
                    if row0[f"{c}_bias10"] > -0.02 or g2_days[c] >= 10:
                        del g2_days[c]
                        continue
                    picks.append(c); nh.append(c)
                else:
                    if not np.isnan(row0[f"{c}_bias10"]) and row0[f"{c}_bias10"] < -0.05:
                        g2_days[c] = 0
                        picks.append(c); nh.append(c)
            held = nh
        else:
            picks = sel_attr(codes, row0, ["商品"], 1)
            held = list(picks)
        for c in picks:
            v = row0[f"{c}_close"]
            if not np.isnan(v):
                buy_ref[c] = v
        vals = [p.iloc[i][f"{c}_ret"] for c in picks if not np.isnan(p.iloc[i][f"{c}_ret"])]
        port[i] = float(np.mean(vals)) if vals else 0.0
    return port


def stat(port):
    nav = np.cumprod(1 + port)
    dd = float(((nav / np.maximum.accumulate(nav)) - 1).min())
    return (nav[-1] - 1) * 100, dd * 100


print("=" * 110)
print("回撤控制进阶（修复后；切池盘=改进切池+确认3天+D2+trail6%）")
print("=" * 110)

rot = run_rot_dd(p, None, market, trail=0.06, use_d2=True)[0]
bhs = {k: bh_port(k) for k in ("等权", "T1锁仓", "V2粘合", "G2超卖")}
print("\n【1】单腿对照：")
for k, v in bhs.items():
    r, d = stat(v)
    print(f"  {k:<8}底仓: {r:+9.1f}%  回撤{d:6.1f}%")
r, d = stat(rot)
print(f"  {'切池+D2+trail':<12}  : {r:+9.1f}%  回撤{d:6.1f}%")

print("\n【2】α 分层（切池×α + 底仓×1−α）：")
print(f"  {'α':<5}{'底仓等权':>22}{'底仓T1锁仓':>22}{'底仓V2粘合':>22}{'底仓G2超卖':>22}")
for a in (0.15, 0.25, 0.35, 0.5):
    line = f"  α={a:<3.2f}"
    for k in ("等权", "T1锁仓", "V2粘合", "G2超卖"):
        combo = a * rot[1:] + (1 - a) * bhs[k][1:]
        r, d = stat(combo)
        line += f"{r:>+10.1f}%/{d:>5.1f}%"
    print(line)

print("\n【3】熊段 G2 超卖替代全池单强（切池+D2+trail 框架）：")
p_g2 = run_rot_bear_g2()
r, d = stat(p_g2)
print(f"  熊段G2: {r:+9.1f}%  回撤{d:6.1f}%  （对照 熊段单强: +1875.4%/−19.4%）")

print("\n【4】极致防御组合：")
combos = [
    ("熊段G2 + T1底仓 α=0.25", p_g2, bhs["T1锁仓"], 0.25),
    ("熊段G2 + V2底仓 α=0.25", p_g2, bhs["V2粘合"], 0.25),
    ("切池 + V2底仓 α=0.25", rot, bhs["V2粘合"], 0.25),
    ("切池 + T1底仓 α=0.15", rot, bhs["T1锁仓"], 0.15),
]
for nm, pr, pb, a in combos:
    combo = a * pr[1:] + (1 - a) * pb[1:]
    r, d = stat(combo)
    print(f"  {nm:<28}: {r:+9.1f}%  回撤{d:6.1f}%")
