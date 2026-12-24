# -*- coding: utf-8 -*-
"""样本外验证: 前60%数据调参, 后40%验证, 检验是否过拟合"""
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
                    "a3": float(r["a3"]) if r["a3"] else None,
                    "a5": float(r["a5"]) if r["a5"] else None,
                    "a20": float(r["a20"]) if r["a20"] else None,
                    "a40": float(r["a40"]) if r["a40"] else None,
                    "a60": float(r["a60"]) if r["a60"] else None,
                    "a80": float(r["a80"]) if r["a80"] else None,
                    "a120": float(r["a120"]) if r["a120"] else None})
            except (ValueError, KeyError): pass
    return rows

def bt(rows, env_div, large, buy_deg, sell_deg, stop, sell_all=False):
    cash, pos, entry = 1.0, 0.0, 0.0
    trades, wins = 0, 0
    prev_a20 = None
    for r in rows:
        a3, a5, a20 = r["a3"], r["a5"], r["a20"]
        lv = r[large]
        if a3 is None or a5 is None or a20 is None or lv is None:
            prev_a20 = a20; continue
        rising = (prev_a20 is not None) and (a20 > prev_a20)
        if pos > 0 and a20 < stop:
            v = pos * r["close"]; cash += v * (1-FEE); trades += 1
            if r["close"] > entry: wins += 1
            pos = 0.0
        env = (a20 > 0) and (a20 - lv > env_div) and (lv > 0)
        sp = a3 - a5
        if env:
            if sp <= -buy_deg and rising and pos < 0.8:
                amt = min(0.2, 0.8 - pos); v = amt * r["close"]
                if cash >= v:
                    cash -= v * (1+FEE)
                    if pos == 0: entry = r["close"]
                    pos += amt
            elif sp >= sell_deg and pos > 0:
                amt = pos if sell_all else pos * 0.2
                v = amt * r["close"]; cash += v * (1-FEE); trades += 1
                if r["close"] > entry: wins += 1
                pos -= amt
                if pos < 1e-9: pos = 0.0
        elif pos > 0 and sp >= sell_deg:
            amt = pos if sell_all else pos * 0.2
            v = amt * r["close"]; cash += v * (1-FEE); trades += 1
            if r["close"] > entry: wins += 1
            pos -= amt
            if pos < 1e-9: pos = 0.0
        prev_a20 = a20
    if pos > 0:
        v = pos * rows[-1]["close"]; cash += v * (1-FEE); trades += 1
        if rows[-1]["close"] > entry: wins += 1
    return cash - 1, trades, wins/trades if trades else 0

codes = [f.name.split("_")[0] for f in sorted(DATA_DIR.glob("*.csv"))]
data = {c: load(c) for c in codes}

# 前60% 调参 (缩小网格), 后40% 验证
train_len = 480
combos = [(large, ed, b, s, st) for large in ["a40","a60","a80","a120"]
          for ed in (0.5, 1.0) for b in (1.0,2.0,3.0) for s in (1.0,2.0,3.0) for st in (0.0,-1.0)]
print(f"调参组合 {len(combos)} 个, 每ETF训练段 {train_len} 根")
scores = []
for (large, ed, b, s, st) in combos:
    rets = []
    for c in codes:
        r = bt(data[c][:train_len], ed, large, b, s, st)
        rets.append(r[0])
    scores.append((sum(rets)/len(rets), large, ed, b, s, st))
scores.sort(reverse=True)
print("\n=== 训练段 TOP10 ===")
for sc in scores[:10]:
    print(f"  {sc[1]} envdiv={sc[2]} buy={sc[3]} sell={sc[4]} stop={sc[5]} → 训练收益 {sc[0]*100:.2f}%")

print("\n=== 前10组合 样本外(后40%)验证 ===")
print(f"{'大周期':>6} {'envdiv':>6} {'买':>3} {'卖':>3} {'止损':>5} {'训练':>8} {'样本外':>8} {'样本外盈利ETF':>10}")
for sc in scores[:10]:
    large, ed, b, s, st = sc[1:]
    oos = [bt(data[c][train_len:], ed, large, b, s, st)[0] for c in codes]
    mean_oos = sum(oos)/len(oos)
    win_etf = sum(1 for x in oos if x > 0)/len(oos)
    print(f"{large:>6} {ed:>6.1f} {b:>3.0f} {s:>3.1f} {st:>5.1f} {sc[0]*100:>7.2f}% {mean_oos*100:>7.2f}% {win_etf*100:>9.0f}%")

# 对比: 全段最优(v3: a40/0.5/3/3/0)
print("\n=== v3 全段最优组合 (a40/0.5/buy3/sell3/stop0) 分段表现 ===")
for c in codes:
    r1 = bt(data[c][:train_len], 0.5, "a40", 3.0, 3.0, 0.0)[0]
    r2 = bt(data[c][train_len:], 0.5, "a40", 3.0, 3.0, 0.0)[0]
    if r1 > 0.03 or r2 > 0.03 or r1 < -0.03 or r2 < -0.03:
        print(f"  {c}: 训练 {r1*100:6.2f}%  样本外 {r2*100:6.2f}%")
