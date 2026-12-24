# -*- coding: utf-8 -*-
"""
均值回归做T v17: 上限4只 + 走弱清仓换下一个
  选池   = 每日 a80>0 按a80最强前10
  持仓上限 = 同时最多 4 只
  买入   = 池内 + 小乖离≤-买阈值且见底 + 持仓数<4 → 加仓一批
  走弱清仓 = a80 ≤ 0 (20日线转弱) → 全平, 让出名额给下一个
  涨了就卖 = 小乖离≥卖阈值且见顶 → 卖一批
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
                    "a60": float(r["a60"]) if r["a60"] else None,
                    "a80": float(r["a80"]) if r["a80"] else None})
            except (ValueError, KeyError): pass
    return rows

def bt(rows_all, buy_th, sell_th, max_pos, max_hold=4, batch=0.25):
    codes = list(rows_all)
    n = min(len(rows_all[c]) for c in codes)
    pos = {c: 0.0 for c in codes}; cost = {c: None for c in codes}
    cash = 1.0; trades = 0; sell_wins = 0
    peak, maxdd = 1.0, 0.0
    prev_s = {c: None for c in codes}
    cur_pool = None; cur_day = None
    for i in range(n):
        day = rows_all[codes[0]][i]["date"][:8]
        if day != cur_day:
            qual = [(rows_all[c][i]["a80"], c) for c in codes
                    if rows_all[c][i]["a80"] is not None and rows_all[c][i]["a80"] > 0]
            qual.sort(reverse=True)
            cur_pool = set(c for _, c in qual[:10])
            cur_day = day
        pool = cur_pool
        # 1) 走弱清仓: 持仓中 a80<=0 → 全平 (让出名额)
        for c in codes:
            r = rows_all[c][i]
            if pos[c] > 0 and r["a80"] is not None and r["a80"] <= 0:
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                if cost[c] is not None and r["close"] > cost[c]: sell_wins += 1
                pos[c] = 0.0; cost[c] = None
        holdings = sum(1 for c in codes if pos[c] > 0)
        for c in codes:
            r = rows_all[c][i]
            a5, a60, a80 = r["a5"], r["a60"], r["a80"]
            if None in (a5, a60, a80):
                prev_s[c] = None; continue
            small = a5 - a60
            ps = prev_s[c]
            bottom = (ps is not None) and (small >= ps)
            top = (ps is not None) and (small <= ps)
            in_pool = c in pool
            # 涨了就卖 (不受池限制)
            if pos[c] > 0 and small >= sell_th and top:
                amt = pos[c]*batch; v = amt*r["close"]
                cash += v*(1-FEE); trades += 1
                if cost[c] is not None and r["close"] > cost[c]: sell_wins += 1
                pos[c] -= amt
                if pos[c] < 1e-9: pos[c] = 0.0; cost[c] = None
            # 买入: 池内 + 持仓数<4
            elif in_pool and small <= -buy_th and bottom and pos[c] < max_pos and holdings < max_hold:
                amt = min(batch, max_pos - pos[c]); v = amt*r["close"]
                if cash >= v:
                    cash -= v*(1+FEE)
                    if cost[c] is None:
                        cost[c] = r["close"]
                    else:
                        cost[c] = (cost[c]*pos[c] + r["close"]*amt)/(pos[c]+amt)
                    pos[c] += amt
                    if pos[c] > 0 and prev_s[c] is None: pass
            prev_s[c] = small
        eq = cash + sum(pos[c]*rows_all[c][i]["close"] for c in codes)
        peak = max(peak, eq); maxdd = max(maxdd, (peak-eq)/peak)
    for c in codes:
        if pos[c] > 0:
            v = pos[c]*rows_all[c][n-1]["close"]; cash += v*(1-FEE); trades += 1
            if cost[c] is not None and rows_all[c][n-1]["close"] > cost[c]: sell_wins += 1
    return cash-1, trades, (sell_wins/trades if trades else 0), maxdd

def main():
    codes = [f.name.split("_")[0] for f in sorted(DATA_DIR.glob("*.csv"))]
    data = {c: load(c) for c in codes}
    print(f"载入 {len(codes)} 只; v17 上限4只 + 走弱清仓换下一个")
    TR = 480
    results = []
    for buy_th in (10.0, 15.0, 20.0):
        for sell_th in (15.0, 20.0, 25.0):
            for max_pos in (0.6, 0.8):
                tr = {c: data[c][:TR] for c in codes}
                r = bt(tr, buy_th, sell_th, max_pos)
                results.append((r[0], buy_th, sell_th, max_pos, r[1], r[2], r[3]))
    results.sort(reverse=True)
    print(f"=== {len(results)} 组合(训练段) ===")
    print(f"{'买乖离':>6} {'卖乖离':>6} {'单票上限':>7} {'收益':>8} {'卖出胜率':>7} {'回撤':>6} {'卖出笔数':>7}")
    for r in results:
        print(f"{r[1]:>6.0f} {r[2]:>6.0f} {r[3]:>7.2f} {r[0]*100:>7.2f}% {r[5]*100:>6.1f}% {r[6]*100:>5.1f}% {r[4]:>7}")
    print("\n=== 前8组合 样本外 ===")
    for r in results[:8]:
        oos = {c: data[c][TR:] for c in codes}
        o = bt(oos, r[1], r[2], r[3])
        print(f"买{r[1]:.0f} 卖{r[2]:.0f} 上限{r[3]:.1f} → 训练 {r[0]*100:.2f}% | OOS {o[0]*100:.2f}% (卖出胜率{o[2]*100:.0f}%, 回撤{o[3]*100:.1f}%)")

if __name__ == "__main__":
    main()
