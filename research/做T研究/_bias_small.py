# -*- coding: utf-8 -*-
"""小乖离 a5-a60 (快线-15日线) 频率分布"""
import sys, csv
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DATA_DIR = Path(r"C:\Users\86134\Desktop\Dovish\research\斜率研究\大池子\30分钟")

smalls, by_etf = [], {}
for f in sorted(DATA_DIR.glob("*.csv")):
    code = f.name.split("_")[0]
    vals = []
    with open(f, encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            try:
                a5 = float(r["a5"]) if r["a5"] else None
                a60 = float(r["a60"]) if r["a60"] else None
                if a5 is None or a60 is None: continue
                vals.append(a5 - a60)
            except (ValueError, KeyError): pass
    smalls.extend(vals); by_etf[code] = vals

n = len(smalls); smalls.sort()
def pct(p): return smalls[int((n-1)*p)]
mean = sum(smalls)/n
sd = (sum((x-mean)**2 for x in smalls)/n)**0.5
print(f"总样本 {n} 根; 小乖离 a5-a60 (快线-15日线)")
print(f"均值 {mean:.2f}° 中位 {pct(0.5):.2f}° 标准差 {sd:.2f}° 最小 {smalls[0]:.2f}° 最大 {smalls[-1]:.2f}°")
print(f"5% {pct(0.05):.2f}° 10% {pct(0.10):.2f}° 25% {pct(0.25):.2f}° 75% {pct(0.75):.2f}° 90% {pct(0.90):.2f}° 95% {pct(0.95):.2f}°")

print(f"\n=== 小乖离 超过阈值 的频率 ===")
print(f"{'阈值':>5} {'|乖离|≥':>10} {'占比':>8} {'负向≤-':>10} {'占比':>8} {'正向≥+':>10} {'占比':>8}")
for th in (10, 15, 20, 25, 30, 35, 40, 45, 50, 60):
    cnt = sum(1 for x in smalls if abs(x) >= th)
    neg = sum(1 for x in smalls if x <= -th)
    pos = sum(1 for x in smalls if x >= th)
    print(f"{th:>5} {cnt:>10} {cnt/n*100:>7.2f}% {neg:>10} {neg/n*100:>7.2f}% {pos:>10} {pos/n*100:>7.2f}%")

print(f"\n2σ 口径: 2σ={2*sd:.1f}° → |乖离|≥{abs(mean)+2*sd:.1f}° 视为异常")

print("\n=== 单ETF 小乖离极端值 ===")
ext = sorted(by_etf.items(), key=lambda kv: -max(abs(min(kv[1])), abs(max(kv[1]))))
for code, vals in ext[:8]:
    print(f"  {code}: 最小 {min(vals):7.2f}°  最大 {max(vals):7.2f}°")
