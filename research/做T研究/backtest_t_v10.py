# -*- coding: utf-8 -*-
"""
均值回归做T v10: 大乖离固定15° + 小乖离对比25°/30°
  选池   = a80>0 + a40前N
  买入   = 大乖离(a20-a80)≤-15° 且 小乖离(a5-a60)≤-小阈值 且 大乖离不再增加(见底)
  卖出   = 大乖离≥+15° 且 小乖离≥+小阈值 且 大乖离不再增加(见顶)
  小阈值 对比 25° vs 30°
"""
import sys, csv
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DATA_DIR = Path(r"C:\Users\86134\Desktop\Dovish\research\斜率研究\大池子\30分钟")
FEE = 0.0002
BIG_TH = 15.0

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

def bt_pool(rows_all, pool_size, small_th, stop_pt, confirm_small=False, batch=0.25, max_pos=0.8):
    codes = list(rows_all)
    n = min(len(rows_all[c]) for c in codes)
    pos = {c: 0.0 for c in codes}; entry = {c: None for c in codes}
    cash = 1.0; trades = wins = 0
    peak, maxdd = 1.0, 0.0
    prev = {c: (None, None) for c in codes}
    for i in range(n):
        qual = [(rows_all[c][i]["a40"], c) for c in codes
                if rows_all[c][i]["a40"] is not None and rows_all[c][i]["a80"] is not None and rows_all[c][i]["a80"] > 0]
        qual.sort(reverse=True)
        pool = set(c for _, c in qual[:pool_size])
        for c in codes:
            r = rows_all[c][i]
            a5, a20, a60, a80 = r["a5"], r["a20"], r["a60"], r["a80"]
            if None in (a5, a20, a60, a80):
                prev[c] = (None, None); continue
            big = a20 - a80; small = a5 - a60
            pb, ps = prev[c]
            # 不再增加: 大乖离走平/反转 (负向见底: big不再下降; 正向见顶: big不再上升)
            big_stop_down = (pb is not None) and (big >= pb)
            big_stop_up = (pb is not None) and (big <= pb)
            small_stop_down = (ps is not None) and (small >= ps)
            small_stop_up = (ps is not None) and (small <= ps)
            if pos[c] > 0 and a20 < -1.0:
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] = 0.0; entry[c] = None
            if pos[c] > 0 and entry[c] is not None and r["close"] < entry[c]*(1-stop_pt):
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                pos[c] = 0.0; entry[c] = None
            if c not in pool:
                prev[c] = (big, small); continue
            sd_ok = (not confirm_small) or small_stop_down
            su_ok = (not confirm_small) or small_stop_up
            if big <= -BIG_TH and small <= -small_th and big_stop_down and sd_ok and pos[c] < max_pos:
                amt = min(batch, max_pos - pos[c]); v = amt*r["close"]
                if cash >= v:
                    cash -= v*(1+FEE)
                    if pos[c] == 0: entry[c] = r["close"]
                    pos[c] += amt
            elif big >= BIG_TH and small >= small_th and big_stop_up and su_ok and pos[c] > 0:
                amt = pos[c]*batch; v = amt*r["close"]
                cash += v*(1-FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] -= amt
                if pos[c] < 1e-9: pos[c] = 0.0; entry[c] = None
            prev[c] = (big, small)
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
    print(f"载入 {len(codes)} 只; 大乖离固定 {BIG_TH}°; 小乖离对比 25°/30°")
    TR = 480
    results = []
    for pool_size in (5, 10):
        for small_th in (25.0, 30.0):
            for stop_pt in (0.0, 0.03):
                for cs in (False, True):
                    tr = {c: data[c][:TR] for c in codes}
                    r = bt_pool(tr, pool_size, small_th, stop_pt, cs)
                    results.append({"pool": pool_size, "small": small_th, "stop": stop_pt,
                        "cs": cs, "ret": r[0], "trades": r[1], "win": r[2], "dd": r[3]})
    results.sort(key=lambda x: -x["ret"])
    print(f"=== {len(results)} 组合(训练段) ===")
    print(f"{'池':>3} {'小乖离':>6} {'止损':>4} {'小确认':>5} {'收益':>8} {'胜率':>6} {'回撤':>6} {'交易':>6}")
    for r in results:
        print(f"{r['pool']:>3} {r['small']:>6.0f} {r['stop']*100:>3.0f}% {str(r['cs']):>5} {r['ret']*100:>7.2f}% {r['win']*100:>5.1f}% {r['dd']*100:>5.1f}% {r['trades']:>6}")
    print("\n=== 样本外验证 ===")
    for r in results[:8]:
        oos = {c: data[c][TR:] for c in codes}
        o = bt_pool(oos, r["pool"], r["small"], r["stop"], r["cs"])
        print(f"池{r['pool']} 小乖离{r['small']:.0f} 止损{r['stop']*100:.0f}% 小确认{r['cs']} → 训练 {r['ret']*100:.2f}% | OOS {o[0]*100:.2f}% (胜率{o[2]*100:.0f}%, 回撤{o[3]*100:.1f}%)")

if __name__ == "__main__":
    main()
