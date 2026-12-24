# -*- coding: utf-8 -*-
"""
v13: 池子每日更换对比 (小乖离信号, v12 最优参数 池10/小20°/止损3%)
  每日池: 每天用当日第一根K线的 a40/a80 定池, 当天固定
  对照:   每根K线重算池 (v12 原版)
"""
import sys, csv
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DATA_DIR = Path(r"C:\Users\86134\Desktop\Dovish\research\斜率研究\大池子\30分钟")
FEE = 0.0002

def load(code):
    rows = []
    with open(DATA_DIR / f"{code}_30分斜率.csv", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append({"date": r["date"], "close": float(r["close"]),
                    "a5": float(r["a5"]) if r["a5"] else None,
                    "a20": float(r["a20"]) if r["a20"] else None,
                    "a40": float(r["a40"]) if r["a40"] else None,
                    "a60": float(r["a60"]) if r["a60"] else None,
                    "a80": float(r["a80"]) if r["a80"] else None})
            except (ValueError, KeyError): pass
    return rows

def bt(rows_all, pool_size, th, stop_pt, daily_pool, batch=0.25, max_pos=0.8):
    codes = list(rows_all)
    n = min(len(rows_all[c]) for c in codes)
    pos = {c: 0.0 for c in codes}; entry = {c: None for c in codes}
    cash = 1.0; trades = wins = 0
    peak, maxdd = 1.0, 0.0
    prev_s = {c: None for c in codes}
    cur_pool = None; cur_day = None
    pool_changes = 0
    for i in range(n):
        day = rows_all[codes[0]][i]["date"][:8]
        if daily_pool:
            if day != cur_day:
                qual = [(rows_all[c][i]["a40"], c) for c in codes
                        if rows_all[c][i]["a40"] is not None and rows_all[c][i]["a80"] is not None and rows_all[c][i]["a80"] > 0]
                qual.sort(reverse=True)
                cur_pool = set(c for _, c in qual[:pool_size])
                cur_day = day
                pool_changes += 1
            pool = cur_pool
        else:
            qual = [(rows_all[c][i]["a40"], c) for c in codes
                    if rows_all[c][i]["a40"] is not None and rows_all[c][i]["a80"] is not None and rows_all[c][i]["a80"] > 0]
            qual.sort(reverse=True)
            pool = set(c for _, c in qual[:pool_size])
        for c in codes:
            r = rows_all[c][i]
            a5, a20, a60, a80 = r["a5"], r["a20"], r["a60"], r["a80"]
            if None in (a5, a20, a60, a80):
                prev_s[c] = None; continue
            small = a5 - a60
            ps = prev_s[c]
            bottom = (ps is not None) and (small >= ps)
            top = (ps is not None) and (small <= ps)
            if pos[c] > 0 and a20 < -1.0:
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] = 0.0; entry[c] = None
            if pos[c] > 0 and entry[c] is not None and r["close"] < entry[c]*(1-stop_pt):
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                pos[c] = 0.0; entry[c] = None
            if c not in pool:
                prev_s[c] = small; continue
            if small <= -th and bottom and pos[c] < max_pos:
                amt = min(batch, max_pos - pos[c]); v = amt*r["close"]
                if cash >= v:
                    cash -= v*(1+FEE)
                    if pos[c] == 0: entry[c] = r["close"]
                    pos[c] += amt
            elif small >= th and top and pos[c] > 0:
                amt = pos[c]*batch; v = amt*r["close"]
                cash += v*(1-FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] -= amt
                if pos[c] < 1e-9: pos[c] = 0.0; entry[c] = None
            prev_s[c] = small
        eq = cash + sum(pos[c]*rows_all[c][i]["close"] for c in codes)
        peak = max(peak, eq); maxdd = max(maxdd, (peak-eq)/peak)
    for c in codes:
        if pos[c] > 0:
            v = pos[c]*rows_all[c][n-1]["close"]; cash += v*(1-FEE); trades += 1
            if entry[c] is not None and rows_all[c][n-1]["close"] > entry[c]: wins += 1
    return cash-1, trades, (wins/trades if trades else 0), maxdd, pool_changes

def main():
    codes = [f.name.split("_")[0] for f in sorted(DATA_DIR.glob("*.csv"))]
    data = {c: load(c) for c in codes}
    print(f"载入 {len(codes)} 只; 对比 每K线换池 vs 每日换池")
    TR = 480
    for daily in (False, True):
        tag = "每日换池" if daily else "每K线换池"
        print(f"\n=== {tag} (池10 小乖离20° 止损3%) ===")
        for seg_name, sl in (("训练段", slice(0, TR)), ("样本外", slice(TR, None))):
            s = {c: data[c][sl] for c in codes}
            r = bt(s, 10, 20.0, 0.03, daily)
            print(f"  {seg_name}: 收益 {r[0]*100:7.2f}%  胜率 {r[2]*100:5.1f}%  回撤 {r[3]*100:5.1f}%  交易 {r[1]:4d}  换池次数 {r[4]}")
    # 全参数小网格对比每日池
    print("\n=== 每日池 全参数(训练段) ===")
    results = []
    for pool_size in (5, 10):
        for th in (15.0, 20.0, 25.0):
            for stop_pt in (0.0, 0.03):
                tr = {c: data[c][:TR] for c in codes}
                r = bt(tr, pool_size, th, stop_pt, True)
                results.append((r[0], pool_size, th, stop_pt, r[1], r[2], r[3]))
    results.sort(reverse=True)
    for r in results[:10]:
        print(f"  池{r[1]} 小乖离{r[2]:.0f} 止损{r[3]*100:.0f}% → 训练 {r[0]*100:7.2f}% 胜率{r[5]*100:5.1f}% 回撤{r[6]*100:5.1f}% 交易{r[4]}")
    print("\n=== 每日池 最优3组合 样本外 ===")
    for r in results[:3]:
        oos = {c: data[c][TR:] for c in codes}
        o = bt(oos, r[1], r[2], r[3], True)
        print(f"  池{r[1]} 小乖离{r[2]:.0f} 止损{r[3]*100:.0f}% → 训练 {r[0]*100:.2f}% | OOS {o[0]*100:.2f}% (胜率{o[2]*100:.0f}%, 回撤{o[3]*100:.1f}%)")

if __name__ == "__main__":
    main()
