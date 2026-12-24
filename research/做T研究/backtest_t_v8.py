# -*- coding: utf-8 -*-
"""
均值回归做T v8: 大区间用20日线 + 小买卖点用15日线
  选池     = a80>0 + a40 前N强
  大区间   = 5日线a20 对 20日线a80 乖离率: ≤-zone_buy → 买入区间; ≥ zone_sell → 卖出区间
  小买卖点 = 快线a5 对 15日线a60 乖离率: 区间内 ≤-buy → 买; ≥ sell → 卖
  分批进出 + 可选止损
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

def bt_pool(rows_all, pool_size, zone_buy, zone_sell, buy_s, sell_s, stop_pt, batch=0.25, max_pos=0.8):
    codes = list(rows_all)
    n = min(len(rows_all[c]) for c in codes)
    pos = {c: 0.0 for c in codes}; entry = {c: None for c in codes}
    cash = 1.0; trades = wins = 0
    peak, maxdd = 1.0, 0.0
    for i in range(n):
        qual = [(rows_all[c][i]["a40"], c) for c in codes
                if rows_all[c][i]["a40"] is not None and rows_all[c][i]["a80"] is not None and rows_all[c][i]["a80"] > 0]
        qual.sort(reverse=True)
        pool = set(c for _, c in qual[:pool_size])
        for c in codes:
            r = rows_all[c][i]
            a5, a20, a60, a80 = r["a5"], r["a20"], r["a60"], r["a80"]
            if None in (a5, a20, a60, a80): continue
            # 止损
            if pos[c] > 0 and a20 < -1.0:
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] = 0.0; entry[c] = None
            if pos[c] > 0 and entry[c] is not None and r["close"] < entry[c]*(1-stop_pt):
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                pos[c] = 0.0; entry[c] = None
            if c not in pool: continue
            big = a20 - a80      # 大区间: 5日 vs 20日乖离
            small = a5 - a60     # 小买卖点: 快线 vs 15日乖离
            if big <= -zone_buy and small <= -buy_s and pos[c] < max_pos:
                amt = min(batch, max_pos - pos[c]); v = amt*r["close"]
                if cash >= v:
                    cash -= v*(1+FEE)
                    if pos[c] == 0: entry[c] = r["close"]
                    pos[c] += amt
            elif big >= zone_sell and small >= sell_s and pos[c] > 0:
                amt = pos[c]*batch; v = amt*r["close"]
                cash += v*(1-FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] -= amt
                if pos[c] < 1e-9: pos[c] = 0.0; entry[c] = None
        eq = cash + sum(pos[c]*rows_all[c][i]["close"] for c in codes)
        peak = max(peak, eq); maxdd = max(maxdd, (peak-eq)/peak)
    for c in codes:
        if pos[c] > 0:
            v = pos[c]*rows_all[c][n-1]["close"]; cash += v*(1-FEE); trades += 1
            if entry[c] is not None and rows_all[c][n-1]["close"] > entry[c]: wins += 1
    return cash-1, trades, (wins/trades if trades else 0), maxdd

def main():
    codes = [f.name.split("_")[0] for f in sorted(DATA_DIR.glob("*.csv"))]
    data = {c: load(c) for c in codes}
    print(f"载入 {len(codes)} 只; 大区间=20日乖离, 小买卖点=15日乖离")
    TR = 480
    results = []
    for pool_size in (5, 10):
        for zone_buy in (1.0, 2.0, 3.0):
            for zone_sell in (1.0, 2.0, 3.0):
                for buy_s in (1.0, 2.0, 3.0):
                    for sell_s in (1.0, 2.0, 3.0):
                        for stop_pt in (0.0, 0.03):
                            tr = {c: data[c][:TR] for c in codes}
                            r = bt_pool(tr, pool_size, zone_buy, zone_sell, buy_s, sell_s, stop_pt)
                            results.append({"pool": pool_size, "zb": zone_buy, "zs": zone_sell,
                                "bs": buy_s, "ss": sell_s, "stop": stop_pt, "ret": r[0], "trades": r[1], "win": r[2], "dd": r[3]})
    results.sort(key=lambda x: -x["ret"])
    print(f"=== {len(results)} 组合(训练段) · TOP12 ===")
    print(f"{'池':>3} {'大买':>4} {'大卖':>4} {'小买':>4} {'小卖':>4} {'止损':>4} {'收益':>8} {'胜率':>6} {'回撤':>6} {'交易':>6}")
    for r in results[:12]:
        print(f"{r['pool']:>3} {r['zb']:>4.1f} {r['zs']:>4.1f} {r['bs']:>4.1f} {r['ss']:>4.1f} {r['stop']*100:>3.0f}% "
              f"{r['ret']*100:>7.2f}% {r['win']*100:>5.1f}% {r['dd']*100:>5.1f}% {r['trades']:>6}")
    print("\n=== 前10组合 样本外(后40%) ===")
    for r in results[:10]:
        oos = {c: data[c][TR:] for c in codes}
        o = bt_pool(oos, r["pool"], r["zb"], r["zs"], r["bs"], r["ss"], r["stop"])
        print(f"池{r['pool']} 大买{r['zb']} 大卖{r['zs']} 小买{r['bs']} 小卖{r['ss']} 止损{r['stop']*100:.0f}% → 训练 {r['ret']*100:.2f}% | OOS {o[0]*100:.2f}% (胜率{o[2]*100:.0f}%, 回撤{o[3]*100:.1f}%)")

if __name__ == "__main__":
    main()
