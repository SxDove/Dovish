# -*- coding: utf-8 -*-
"""分析 5日线对20日线乖离率(a20-a80) 的实际分布"""
import sys, csv
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DATA_DIR = Path(r"C:\Users\86134\Desktop\Dovish\research\斜率研究\大池子\30分钟")

bigs, smalls = [], []
by_etf_big = {}
for f in sorted(DATA_DIR.glob("*.csv")):
    code = f.name.split("_")[0]
    rows = []
    with open(f, encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            try:
                a5 = float(r["a5"]) if r["a5"] else None
                a20 = float(r["a20"]) if r["a20"] else None
                a60 = float(r["a60"]) if r["a60"] else None
                a80 = float(r["a80"]) if r["a80"] else None
                if a5 is None or a20 is None or a60 is None or a80 is None: continue
                rows.append((a20-a80, a5-a60))
            except (ValueError, KeyError): pass
    if not rows: continue
    vals = [r[0] for r in rows]
    bigs.extend(vals)
    smalls.extend([r[1] for r in rows])
    by_etf_big[code] = vals

n = len(bigs)
bigs.sort(); smalls.sort()
print(f"总样本: {n} 根K线 (43只ETF × 800根)")
def pct(arr, p): return arr[int((len(arr)-1)*p)]
print(f"\n=== 大乖离 a20-a80 (5日线-20日线) 分布 ===")
print(f"  均值 {sum(bigs)/n:.2f}°  中位 {pct(bigs,0.5):.2f}°  标准差 {(sum((x-sum(bigs)/n)**2 for x in bigs)/n)**0.5:.2f}°")
print(f"  最小 {bigs[0]:.2f}°  最大 {bigs[-1]:.2f}°")
print(f"  5%分位 {pct(bigs,0.05):.2f}°  10% {pct(bigs,0.10):.2f}°  25% {pct(bigs,0.25):.2f}°")
print(f"  75% {pct(bigs,0.75):.2f}°  90% {pct(bigs,0.90):.2f}°  95% {pct(bigs,0.95):.2f}°")

print(f"\n=== 大乖离 超过阈值 的频率(双边) ===")
for th in (5, 10, 15, 20, 25, 30, 35, 40, 45, 50):
    cnt = sum(1 for x in bigs if abs(x) >= th)
    neg = sum(1 for x in bigs if x <= -th)
    pos = sum(1 for x in bigs if x >= th)
    print(f"  |乖离|≥{th}°: {cnt:6d} ({cnt/n*100:.2f}%)   负向≤-{th}: {neg:6d} ({neg/n*100:.2f}%)   正向≥+{th}: {pos:6d} ({pos/n*100:.2f}%)")

print(f"\n=== 小乖离 a5-a60 (快线-15日线) 分布 ===")
print(f"  均值 {sum(smalls)/n:.2f}°  中位 {pct(smalls,0.5):.2f}°  标准差 {(sum((x-sum(smalls)/n)**2 for x in smalls)/n)**0.5:.2f}°")
print(f"  5% {pct(smalls,0.05):.2f}°  95% {pct(smalls,0.95):.2f}°")

print(f"\n=== 单ETF 大乖离最极端值(看异常一般几度) ===")
ext = sorted(by_etf_big.items(), key=lambda kv: -max(abs(min(kv[1])), abs(max(kv[1]))))
for code, vals in ext[:8]:
    print(f"  {code}: 最小 {min(vals):6.2f}°  最大 {max(vals):6.2f}°")

# 常见"异常"定义: |bias| ≥ 2σ
mean = sum(bigs)/n; sd = (sum((x-mean)**2 for x in bigs)/n)**0.5
cnt2s = sum(1 for x in bigs if abs(x-mean) >= 2*sd)
print(f"\n=== 2σ 口径 ===")
print(f"  2σ = {2*sd:.2f}° → |乖离-均值| ≥ {2*sd:.1f}° 的天数: {cnt2s} ({cnt2s/n*100:.1f}%)")
print(f"  即 |乖离| ≥ {abs(mean)+2*sd:.1f}° 视为异常")
