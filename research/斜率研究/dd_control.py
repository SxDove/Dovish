# -*- coding: utf-8 -*-
"""
回撤控制研究（2026-08）：改进切池+确认3天（+1054.53%）的回撤归因与风控变体扫描
- 归因：最大回撤区间在哪、当时状态与持仓、各状态段收益/回撤
- 变体：+trail6% / +D2+trail / 熊段top3降集中 / 牛段top5 / α分层（+等权底仓）
用法：unset http_proxy https_proxy all_proxy && cd 斜率研究 && PYTHONIOENCODING=utf-8 ../../backend/.venv/Scripts/python dd_control.py
"""

from pathlib import Path
from collections import Counter
import numpy as np
import pandas as pd

from market_timing_pool import build_panel, load_market, sel_attr, max_dd

HERE = Path(__file__).resolve().parent


def conf_state(seq, n):
    out, last = [], seq[0]
    for i in range(len(seq)):
        if i >= n - 1 and len(set(seq[i - n + 1:i + 1])) == 1:
            last = seq[i]
        out.append(last)
    return out


def state_of_row(market, ds):
    if ds not in market.index:
        return "?"
    a20 = market.loc[ds, "a20"]
    if np.isnan(a20):
        return "?"
    return "牛" if a20 > 5 else ("熊" if a20 < -5 else "震荡")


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


def run_rot_dd(p, selector, market, trail=None, use_d2=False, k_bear=1, k_bull=3):
    """确认3天切池 + 多票风控：trail=自信号日收盘回落>trail 触发次日空仓；
    D2=任一持仓 A5 单日<-20° 触发次日空仓；次日空仓后恢复选强。
    返回 (port, picks_hist, cs)"""
    n = len(p)
    all_days = list(p.index)
    seq = [state_of_row(market, d) for d in all_days]
    cs = pd.Series(conf_state(seq, 3), index=all_days)
    port = np.zeros(n)
    buy_ref = {}
    held = []
    picks_hist = []
    turns = 0
    held_days = 0
    skip = 0
    prev = None
    codes = sorted(set(c[:-4] for c in p.columns if c.endswith("_a10")))
    for i in range(1, n):
        if skip > 0:
            skip -= 1
            held = []
            port[i] = 0.0
            picks_hist.append([])
            prev = None
            continue
        # 持有监控（昨日持仓 vs 今日行情）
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
            picks_hist.append([])
            prev = None
            continue
        st = cs.loc[p.index[i - 1]]
        row0 = p.iloc[i - 1]
        if st == "牛":
            picks = sel_attr(codes, row0, ["成长"], k_bull)
        elif st == "熊":
            picks = sel_topk(codes, row0, k_bear)
        else:
            picks = sel_attr(codes, row0, ["商品"], 1)
        held = list(picks)
        for c in picks:
            v = row0[f"{c}_close"]
            if not np.isnan(v):
                buy_ref[c] = v
        vals = [p.iloc[i][f"{c}_ret"] for c in picks if not np.isnan(p.iloc[i][f"{c}_ret"])]
        port[i] = float(np.mean(vals)) if vals else 0.0
        picks_hist.append(held)
        if held:
            held_days += 1
        if held != prev:
            turns += 1
            prev = held
    return port, picks_hist, cs, turns, held_days


def dd_report(port, cs, picks_hist, p, name):
    nav = np.cumprod(1 + port)
    peak = np.maximum.accumulate(nav)
    dd = nav / peak - 1
    dip = int(np.argmin(dd))
    peak_i = int(np.argmax(nav[:dip])) if dip > 0 else 0
    print(f"  {name:<34} 累计{(nav[-1]-1)*100:+8.1f}%  回撤{dd[dip]*100:6.1f}%  "
          f"区间 {p.index[peak_i]}~{p.index[dip]}（{dip-peak_i}天）")
    if dip - peak_i > 2:
        seg = cs.iloc[peak_i:dip + 1]
        print(f"     区间状态: {dict(seg.value_counts())}")
        cnt = Counter()
        for h in picks_hist[peak_i:dip + 1]:
            for c in h:
                cnt[c] += 1
        if cnt:
            top = ", ".join(f"{c}x{n}" for c, n in cnt.most_common(6))
            print(f"     区间持仓: {top}")
    for st in ("牛", "熊", "震荡"):
        mask = (cs == st).values[1:]
        seg_nav = np.cumprod(1 + np.where(mask, port[1:], 0))
        seg_ret = float(seg_nav[-1]) - 1
        seg_dd = max_dd(np.where(mask, port[1:], 0))
        print(f"     {st}段: 累计{seg_ret*100:+7.1f}%  回撤{seg_dd*100:6.1f}%")


if __name__ == "__main__":
    p, dfs = build_panel()
    codes = sorted(set(c[:-4] for c in p.columns if c.endswith("_a10")))
    market = load_market()
    n = len(p)
    bh = p[[f"{c}_ret" for c in codes]].mean(axis=1).fillna(0).values
    base = float((1 + bh[1:]).prod()) - 1

    print("=" * 100)
    print(f"回撤控制研究（改进切池+确认3天底座；基准 43只等权 {base*100:+.2f}%）")
    print("=" * 100)

    # ═══ 1. 基线复现 + 回撤归因 ═══
    print("\n【1】基线：改进切池+确认3天（应≈+1054.53%/−35.7% 校验）")
    port0, hist0, cs0, t0, h0 = run_rot_dd(p, None, market)
    dd_report(port0, cs0, hist0, p, "确认3天 裸切池（基线）")

    # ═══ 2. 风控变体扫描（确认3天底座） ═══
    print("\n【2】风控变体（确认3天底座）：")
    variants = [
        ("+trail6%", dict(trail=0.06)),
        ("+D2", dict(use_d2=True)),
        ("+D2+trail6%", dict(trail=0.06, use_d2=True)),
        ("+trail4%", dict(trail=0.04)),
        ("+trail8%", dict(trail=0.08)),
        ("熊段top3", dict(k_bear=3)),
        ("牛段top5", dict(k_bull=5)),
        ("熊top3+trail6%", dict(k_bear=3, trail=0.06)),
        ("熊top3+D2+trail", dict(k_bear=3, trail=0.06, use_d2=True)),
    ]
    rows = []
    for nm, kw in variants:
        port, hist, cs, turns, hd = run_rot_dd(p, None, market, **kw)
        nav = np.cumprod(1 + port)
        dd = float(((nav / np.maximum.accumulate(nav)) - 1).min())
        ann_t = turns / (len(port) / 252)
        rows.append((nm, (nav[-1] - 1) * 100, dd * 100, ann_t))
        print(f"  {nm:<22} 累计{(nav[-1]-1)*100:+9.1f}%  回撤{dd*100:6.1f}%  换手{ann_t:5.0f}次/年")

    # ═══ 3. α 分层（切池 × α + 等权底仓 (1−α)） ═══
    print("\n【3】α 分层（切池盘 × α + 43只等权底仓 × (1−α)）：")
    port_r = {nm: run_rot_dd(p, None, market, **kw)[0] for nm, kw in
              [("裸切池", {}), ("+D2+trail6%", dict(trail=0.06, use_d2=True))]}
    for nm, pr in port_r.items():
        line = f"  {nm:<14}"
        for a in (0.2, 0.35, 0.5, 0.8):
            combo = a * pr[1:] + (1 - a) * bh[1:]
            nav = np.cumprod(1 + combo)
            dd = float(((nav / np.maximum.accumulate(nav)) - 1).min())
            line += f"  α={a}  { (nav[-1]-1)*100:+8.1f}%/{dd*100:5.1f}%"
        print(line)

    # ═══ 4. 极端防御组合 ═══
    print("\n【4】极端防御组合：")
    combo_setups = [
        ("熊top3+trail6%, α=0.35", dict(k_bear=3, trail=0.06), 0.35),
        ("+D2+trail, α=0.35", dict(trail=0.06, use_d2=True), 0.35),
        ("熊top3+D2+trail, α=0.35", dict(k_bear=3, trail=0.06, use_d2=True), 0.35),
    ]
    for nm, kw, a in combo_setups:
        pr, _, _, _, _ = run_rot_dd(p, None, market, **kw)
        combo = a * pr[1:] + (1 - a) * bh[1:]
        nav = np.cumprod(1 + combo)
        dd = float(((nav / np.maximum.accumulate(nav)) - 1).min())
        print(f"  {nm:<26} 累计{(nav[-1]-1)*100:+8.1f}%  回撤{dd*100:5.1f}%")
