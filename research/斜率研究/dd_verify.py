# -*- coding: utf-8 -*-
"""验证：+D2+trail6% 切池的收益构成（年拆/触发统计/收益集中度/α分层回撤检查）"""
import numpy as np, pandas as pd
from dd_control import run_rot_dd, conf_state, state_of_row
from market_timing_pool import build_panel, load_market, sel_attr, max_dd

p, dfs = build_panel()
codes = sorted(set(c[:-4] for c in p.columns if c.endswith("_a10")))
market = load_market()


def sel_topk(codes, row, k):
    cand = []
    for c in codes:
        a10 = row[f"{c}_a10"]
        if np.isnan(a10) or a10 <= 0:
            continue
        if not (row[f"{c}_a20"] > 0):
            continue
        cand.append((c, a10))
    cand.sort(key=lambda x: x[1], reverse=True)
    return [c for c, _ in cand[:k]]

# ═══ 1. +D2+trail6% 年拆 + 触发统计 ═══
port, hist, cs, turns, hd = run_rot_dd(p, None, market, trail=0.06, use_d2=True)
dates = list(p.index)

# 重算触发统计（逐日判断）
n_d2 = n_trail = n_skip = 0
buy_ref = {}
held = []
skip = 0
for i in range(1, len(p)):
    if skip > 0:
        skip -= 1
        n_skip += 1
        held = []
        continue
    trig = False
    if held:
        row1 = p.iloc[i]
        for c in held:
            if not np.isnan(row1[f"{c}_a5_d"]) and row1[f"{c}_a5_d"] < -20:
                trig = True; n_d2 += 1; break
        if not trig:
            for c in held:
                if c in buy_ref and not np.isnan(row1[f"{c}_close"]) \
                        and row1[f"{c}_close"] <= buy_ref[c] * 0.94:
                    trig = True; n_trail += 1; break
    if trig:
        skip = 1
        held = []
        continue
    st = cs.loc[p.index[i - 1]]
    row0 = p.iloc[i - 1]
    picks = sel_attr(codes, row0, ["成长"], 3) if st == "牛" else \
            (sel_topk(codes, row0, 1) if st == "熊" else sel_attr(codes, row0, ["商品"], 1))
    held = list(picks)
    for c in picks:
        v = row0[f"{c}_close"]
        if not np.isnan(v):
            buy_ref[c] = v

print(f"D2 触发 {n_d2} 次 / trail 触发 {n_trail} 次 / 空仓 {n_skip} 天 / 共{len(p)}天")
nav = np.cumprod(1 + port)
dd = float(((nav / np.maximum.accumulate(nav)) - 1).min())
print(f"累计 {(nav[-1]-1)*100:+.1f}%  回撤 {dd*100:.1f}%")

# 年拆（按自然年 8-21 起）
for a, b in (("第1年", "20230821"), ("第2年", "20240821"), ("第3年", "20250821")):
    idx = [i for i, d in enumerate(dates) if d >= b]
    if not idx:
        continue
    sub = port[idx[0]:]
    seg_nav = np.cumprod(1 + sub)
    seg_dd = max_dd(sub)
    print(f"  {a}（{dates[idx[0]]}~{dates[-1]}，{len(sub)}天）: {seg_nav[-1]*100:+8.1f}%  回撤{seg_dd*100:5.1f}%")

# ═══ 2. 收益集中度 ═══
s = pd.Series(port[1:], index=dates[1:]).sort_values(ascending=False)
print(f"\ntop10 盈利日: " + ", ".join(f"{d}:{v*100:+.1f}%" for d, v in s.head(10).items()))
print(f"top10 亏损日: " + ", ".join(f"{d}:{v*100:+.1f}%" for d, v in s.tail(10).items()))
pos = (port[1:] > 0).mean()
print(f"正收益日占比 {pos*100:.1f}%（日均 {port[1:].mean()*100:+.3f}%）")

# ═══ 3. α分层回撤检查（α=0.8 为何回撤 < 切池自身） ═══
bh = p[[f"{c}_ret" for c in codes]].mean(axis=1).fillna(0).values[1:]
for a in (0.2, 0.5, 0.8, 1.0):
    combo = a * port[1:] + (1 - a) * bh
    cn = np.cumprod(1 + combo)
    cdd = float(((cn / np.maximum.accumulate(cn)) - 1).min())
    # 组合回撤区间
    ddp = cn / np.maximum.accumulate(cn) - 1
    dip = int(np.argmin(ddp))
    peak_i = int(np.argmax(cn[:dip])) if dip > 0 else 0
    print(f"α={a}: 累计{(cn[-1]-1)*100:+8.1f}%  回撤{cdd*100:5.1f}%  回撤区间 {dates[peak_i]}~{dates[dip]}")
    # 同区间内两腿各自的回撤
    rot_n = np.cumprod(1 + port[1:]); bh_n = np.cumprod(1 + bh)
    rdd = float(((rot_n[peak_i:dip] / np.maximum.accumulate(rot_n[peak_i:dip])) - 1).min()) if dip > peak_i else 0
    bdd = float(((bh_n[peak_i:dip] / np.maximum.accumulate(bh_n[peak_i:dip])) - 1).min()) if dip > peak_i else 0
    print(f"    同区间内: 切池腿回撤 {rdd*100:.1f}%  等权腿回撤 {bdd*100:.1f}%")

# ═══ 4. 费用敏感度 ═══
for cost in (0.1, 0.2):
    r = float((1 + port).prod()) - 1
    print(f"费用{cost}%/次双边（{turns}次换手）: {r*100 - turns*cost:+.1f}%")
