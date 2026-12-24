# -*- coding: utf-8 -*-
import sys, csv
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DATA_DIR = Path(r"C:\Users\86134\Desktop\Dovish\research\斜率研究\大池子\30分钟")

def load(code):
    rows = []
    with open(DATA_DIR / f"{code}_30分斜率.csv", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            try: rows.append((r["date"], float(r["close"]), r["a80"] if r["a80"] else None))
            except (ValueError, KeyError): pass
    return rows

codes = [f.name.split("_")[0] for f in sorted(DATA_DIR.glob("*.csv"))]
print("=== 各ETF: 训练段(前60%) vs 样本外(后40%) 区间收益 ===")
train_total = oos_total = 0
for c in codes:
    rows = load(c)
    n = len(rows)
    tr = n * 3 // 5
    # 用边界前后收盘算区间收益
    c0 = rows[0][1]; c_tr = rows[tr-1][1]; c_end = rows[-1][1]
    r_tr = (c_tr/c0 - 1) * 100
    r_oos = (c_end/c_tr - 1) * 100
    train_total += r_tr; oos_total += r_oos
    flag = "◀OOS大跌" if r_oos < -5 else ("▲OOS大涨" if r_oos > 5 else "")
    print(f"  {c}: 训练 {r_tr:6.2f}%  样本外 {r_oos:6.2f}%  {flag}")
print(f"\n均值: 训练 {train_total/len(codes):.2f}%  样本外 {oos_total/len(codes):.2f}%")
print(f"样本外(后40%)下跌ETF数: {sum(1 for c in codes if (load(c)[-1][1]/load(c)[int(len(load(c))*3/5)-1][1]-1)*100 < 0)}/{len(codes)}")
