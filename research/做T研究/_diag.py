# -*- coding: utf-8 -*-
"""诊断: 最佳组合逐ETF收益 + 手续费影响 + 单ETF交易明细"""
import sys, math, csv
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DATA_DIR = Path(r"C:\Users\86134\Desktop\Dovish\research\斜率研究\大池子\30分钟")

def load(code):
    rows = []
    with open(DATA_DIR / f"{code}_30分斜率.csv", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append({"date": r["date"], "close": float(r["close"]),
                             "a3": float(r["a3"]) if r["a3"] else None,
                             "a5": float(r["a5"]) if r["a5"] else None,
                             "a20": float(r["a20"]) if r["a20"] else None,
                             "a40": float(r["a40"]) if r["a40"] else None,
                             "a60": float(r["a60"]) if r["a60"] else None,
                             "a80": float(r["a80"]) if r["a80"] else None,
                             "a120": float(r["a120"]) if r["a120"] else None})
            except (ValueError, KeyError): pass
    return rows

def bt(rows, fee, log=False):
    cash, pos, entry = 1.0, 0.0, 0.0
    trades, wins, buys = 0, 0, 0
    peak, maxdd = 1.0, 0.0
    env = False
    logs = []
    for r in rows:
        if r["a3"] is None or r["a5"] is None or r["a20"] is None or r["a40"] is None: continue
        new_env = r["a20"] > 0 and (r["a20"] - r["a40"] > 0.5)
        if env and not new_env:
            if pos > 0:
                val = pos * r["close"]; cash += val * (1 - fee); pos = 0
                trades += 1
                if log: logs.append(f"  强平 {r['date']} @{r['close']}")
            env = False
        env = new_env
        if not env: continue
        sp = r["a3"] - r["a5"]
        if sp <= -4.0 and pos < 1.0:
            amt = min(0.25, 1.0 - pos); v = amt * r["close"]
            if cash >= v:
                cash -= v * (1 + fee)
                if pos == 0: entry = r["close"]
                pos += amt; buys += 1
                if log: logs.append(f"  买 {r['date']} @{r['close']} a3-a5={sp:.1f} pos={pos:.2f}")
        elif sp >= 4.0 and pos > 0:
            amt = pos * 0.25; v = amt * r["close"]
            cash += v * (1 - fee); trades += 1
            if r["close"] > entry: wins += 1
            pos -= amt
            if log: logs.append(f"  卖 {r['date']} @{r['close']} a3-a5={sp:.1f} pos={pos:.2f} pnl={((r['close']/entry-1)*100):.2f}%")
        eq = cash + pos * r["close"]
        peak = max(peak, eq); maxdd = max(maxdd, (peak-eq)/peak)
    if pos > 0:
        v = pos * rows[-1]["close"]; cash += v * (1-fee); trades += 1
    return cash - 1, trades, wins/trades if trades else 0, buys, maxdd

codes = [f.name.split("_")[0] for f in sorted(DATA_DIR.glob("*.csv"))]
print("=== 逐ETF收益 (a40/env0.5/buy4/sell4) 带费 vs 无费 ===")
tot_f, tot_nf = 0, 0
for c in codes:
    rows = load(c)
    rf = bt(rows, 0.0002)[0]
    rnf = bt(rows, 0.0)[0]
    tot_f += rf; tot_nf += rnf
    flag = "◀" if rf < -0.02 else ("▲" if rf > 0.02 else "")
    print(f"  {c}: 带费 {rf*100:7.2f}%  无费 {rnf*100:7.2f}%  {flag}")
print(f"\n合计: 带费 {tot_f*100:.2f}%  无费 {tot_nf*100:.2f}%  (差={ (tot_nf-tot_f)*100:.2f}% = 手续费)")

print("\n=== 518880 交易明细(前60条) ===")
for line in bt(load("518880"), 0.0002, log=True)[5][:60]:
    print(line)
