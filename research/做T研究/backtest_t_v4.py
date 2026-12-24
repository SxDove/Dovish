# -*- coding: utf-8 -*-
"""
均值回归做T v4: 大周期度数强度过滤
用户关键修正: 大周期斜率必须大于一定度数(度数大=强), 之前只要求>0太松
  1. 环境: a20>env_min 且 (a20-large)>env_div 且 large > large_min(度数强度, 核心新参数)
  2. 动量选强: 近期 a20 均值前50% + 大周期度数>0
  3. 买入: 环境内 a3-a5<=-buy_deg 且 a20上升, 分批0.2, 上限0.8
  4. 卖出: a3-a5>=sell_deg 分批卖
  5. 单笔止损: 持仓亏损 > stop_pt% 全平 (治"亏损不对称")
  6. 硬止损: a20<stop 全平
  训练段(前60%)调参 + 样本外(后40%)验证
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
                    "a3": float(r["a3"]) if r["a3"] else None,
                    "a5": float(r["a5"]) if r["a5"] else None,
                    "a20": float(r["a20"]) if r["a20"] else None,
                    "a40": float(r["a40"]) if r["a40"] else None,
                    "a60": float(r["a60"]) if r["a60"] else None,
                    "a80": float(r["a80"]) if r["a80"] else None,
                    "a120": float(r["a120"]) if r["a120"] else None})
            except (ValueError, KeyError): pass
    return rows

def bt(rows, env_min, env_div, large, large_min, buy_deg, sell_deg, stop, stop_pt):
    cash, pos, entry, peak_pos = 1.0, 0.0, None, 1.0
    trades, wins = 0, 0
    prev_a20 = None
    for r in rows:
        a3, a5, a20 = r["a3"], r["a5"], r["a20"]
        lv = r[large]
        if a3 is None or a5 is None or a20 is None or lv is None:
            prev_a20 = a20; continue
        rising = (prev_a20 is not None) and (a20 > prev_a20)
        # 硬止损
        if pos > 0 and a20 < stop:
            v = pos * r["close"]; cash += v * (1 - FEE); trades += 1
            if entry is not None and r["close"] > entry: wins += 1
            pos = 0.0; entry = None
        # 单笔止损
        if pos > 0 and entry is not None and r["close"] < entry * (1 - stop_pt):
            v = pos * r["close"]; cash += v * (1 - FEE); trades += 1
            wins += 0
            pos = 0.0; entry = None
        # 环境: 大周期必须 > large_min 度数
        env = (a20 > env_min) and (a20 - lv > env_div) and (lv > large_min)
        sp = a3 - a5
        if env:
            if sp <= -buy_deg and rising and pos < 0.8:
                amt = min(0.2, 0.8 - pos); v = amt * r["close"]
                if cash >= v:
                    cash -= v * (1 + FEE)
                    if pos == 0: entry = r["close"]
                    pos += amt
            elif sp >= sell_deg and pos > 0:
                amt = pos * 0.2; v = amt * r["close"]
                cash += v * (1 - FEE); trades += 1
                if entry is not None and r["close"] > entry: wins += 1
                pos -= amt
                if pos < 1e-9: pos = 0.0; entry = None
        elif pos > 0 and sp >= sell_deg:
            amt = pos * 0.2; v = amt * r["close"]
            cash += v * (1 - FEE); trades += 1
            if entry is not None and r["close"] > entry: wins += 1
            pos -= amt
            if pos < 1e-9: pos = 0.0; entry = None
        prev_a20 = a20
    if pos > 0:
        v = pos * rows[-1]["close"]; cash += v * (1 - FEE); trades += 1
        if entry is not None and rows[-1]["close"] > entry: wins += 1
    return cash - 1, trades, (wins / trades if trades else 0)

def main():
    codes = [f.name.split("_")[0] for f in sorted(DATA_DIR.glob("*.csv"))]
    data = {c: load(c) for c in codes}
    # 动量预选: 近期a20均值 + 大周期a120度数>0
    mom = {}
    for c in codes:
        vals = [r["a20"] for r in data[c][-60:] if r["a20"] is not None]
        l120 = [r["a120"] for r in data[c][-60:] if r["a120"] is not None]
        mom[c] = (sum(vals)/len(vals) if vals else 0) + (sum(l120)/len(l120) if l120 else 0)
    strong = [c for c, _ in sorted(mom.items(), key=lambda x: -x[1])[: int(len(codes) * 0.5)]]
    print(f"动量+大周期度数选强 → {len(strong)} 只")

    TR = 480  # 训练段长度
    combos = [(large, em, ed, lm, b, s, st, spt)
              for large in ["a40","a60","a80","a120"]
              for em in (0.5, 1.0)
              for ed in (0.5, 1.0)
              for lm in (0.5, 1.0, 2.0, 3.0)
              for b in (1.0, 2.0, 3.0)
              for s in (1.0, 2.0, 3.0)
              for st in (0.0, -1.0)
              for spt in (0.0, 0.015, 0.03)]
    print(f"训练调参 {len(combos)} 组合...")
    scores = []
    for (large, em, ed, lm, b, s, st, spt) in combos:
        rets = [bt(data[c][:TR], em, ed, large, lm, b, s, st, spt)[0] for c in strong]
        scores.append((sum(rets)/len(rets), large, em, ed, lm, b, s, st, spt))
    scores.sort(reverse=True)
    print("\n=== 训练段 TOP12 ===")
    for sc in scores[:12]:
        print(f"  {sc[1]} em={sc[2]} ed={sc[3]} 大周期度数>{sc[4]} 买={sc[5]} 卖={sc[6]} 止损={sc[7]} 单笔止损={sc[8]} → {sc[0]*100:.2f}%")

    print("\n=== 样本外(后40%)验证 TOP12 ===")
    print(f"{'大周期':>6} {'度数>':>5} {'买':>3} {'卖':>3} {'单笔止损':>7} {'训练':>8} {'样本外':>8} {'OOS盈利ETF':>9}")
    for sc in scores[:12]:
        large, em, ed, lm, b, s, st, spt = sc[1:]
        oos = [bt(data[c][TR:], em, ed, large, lm, b, s, st, spt)[0] for c in strong]
        mo = sum(oos)/len(oos); we = sum(1 for x in oos if x > 0)/len(oos)
        print(f"{large:>6} {lm:>5.1f} {b:>3.0f} {s:>3.1f} {spt:>7.3f} {sc[0]*100:>7.2f}% {mo*100:>7.2f}% {we*100:>8.0f}%")

if __name__ == "__main__":
    main()
