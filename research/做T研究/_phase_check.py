# -*- coding: utf-8 -*-
"""核对 30分钟数据窗口内的市场阶段 (2026-03-30 ~ 2026-08-21)"""
import sys, csv
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DATA_DIR = Path(r"C:\Users\86134\Desktop\Dovish\research\斜率研究\大池子\30分钟")

# 每只ETF的 (date, close)
data = {}
for f in sorted(DATA_DIR.glob("*.csv")):
    code = f.name.split("_")[0]
    rows = []
    with open(f, encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            try: rows.append((r["date"], float(r["close"])))
            except (ValueError, KeyError): pass
    data[code] = rows

# 分段边界 (用户描述的阶段)
phases = [("03-30~05-14", "20260330", "20260514"),
          ("05-14~06-10", "20260514", "20260610"),
          ("06-10~06-23", "20260610", "20260623"),
          ("06-23~07-22", "20260623", "20260722"),
          ("07-22~08-21", "20260722", "20260821")]
print("=== 各阶段 ETF 平均/上涨占比 (等权) ===")
print(f"{'阶段':>16} {'平均收益':>8} {'上涨占比':>8} {'中位':>8}")
for name, s, e in phases:
    rets = []
    for code, rows in data.items():
        # 找 s 后第一根 和 e 前最后一根
        in_r = [r for r in rows if r[0] >= s and r[0] <= e]
        if len(in_r) < 2: continue
        c0 = in_r[0][1]; c1 = in_r[-1][1]
        rets.append((c1/c0 - 1) * 100)
    avg = sum(rets)/len(rets)
    up = sum(1 for x in rets if x > 0)/len(rets)
    med = sorted(rets)[len(rets)//2]
    print(f"{name:>16} {avg:>7.2f}% {up*100:>7.0f}% {med:>7.2f}%")

# 全窗口整体
print("\n=== 整段 03-30~08-21 ===")
rets = []
for code, rows in data.items():
    c0 = rows[0][1]; c1 = rows[-1][1]
    rets.append((c1/c0-1)*100)
print(f"平均 {sum(rets)/len(rets):.2f}%  上涨 {sum(1 for x in rets if x>0)/len(rets)*100:.0f}%")

# 训练/OOS 边界: 480根 ≈ 哪一天
first = data["518880"][0][0]
b480 = data["518880"][479][0]
last = data["518880"][-1][0]
print(f"\n数据范围: {first} ~ {last}; 训练段前60%截止: {b480}")
