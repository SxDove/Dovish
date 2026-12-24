# -*- coding: utf-8 -*-
"""
均值回归做T v9: 乖离率"不再增加"反转确认 + 阈值5~50度两两组合
用户修正:
  1. 买入 = 等乖离率不再增加(见底)才买, 不是过阈值就买
     - 买入: 大乖离≤-大阈值 且 小乖离≤-小阈值 且 大乖离不再增加(走平/反转)
     - 卖出: 大乖离≥+大阈值 且 小乖离≥+小阈值 且 大乖离不再增加(见顶)
  2. 两个乖离率(大=a20-a80, 小=a5-a60) 阈值 5~50度 两两组合测试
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

def bt_pool(rows_all, pool_size, big_th, small_th, stop_pt, batch=0.25, max_pos=0.8):
    codes = list(rows_all)
    n = min(len(rows_all[c]) for c in codes)
    pos = {c: 0.0 for c in codes}; entry = {c: None for c in codes}
    cash = 1.0; trades = wins = 0
    peak, maxdd = 1.0, 0.0
    prev_big = {c: None for c in codes}
    for i in range(n):
        qual = [(rows_all[c][i]["a40"], c) for c in codes
                if rows_all[c][i]["a40"] is not None and rows_all[c][i]["a80"] is not None and rows_all[c][i]["a80"] > 0]
        qual.sort(reverse=True)
        pool = set(c for _, c in qual[:pool_size])
        for c in codes:
            r = rows_all[c][i]
            a5, a20, a60, a80 = r["a5"], r["a20"], r["a60"], r["a80"]
            if None in (a5, a20, a60, a80):
                prev_big[c] = None; continue
            big = a20 - a80
            small = a5 - a60
            pb = prev_big[c]
            big_stop_decrease = (pb is not None) and (big >= pb)   # 不再增加(负数方向走平/反转)
            big_stop_increase = (pb is not None) and (big <= pb)   # 不再增加(正数方向走平/反转)
            # 止损
            if pos[c] > 0 and a20 < -1.0:
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] = 0.0; entry[c] = None
            if pos[c] > 0 and entry[c] is not None and r["close"] < entry[c]*(1-stop_pt):
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                pos[c] = 0.0; entry[c] = None
            if c not in pool:
                prev_big[c] = big; continue
            # 买入: 双乖离深负 + 大乖离不再增加(见底)
            if (big <= -big_th and small <= -small_th and big_stop_decrease and pos[c] < max_pos):
                amt = min(batch, max_pos - pos[c]); v = amt*r["close"]
                if cash >= v:
                    cash -= v*(1+FEE)
                    if pos[c] == 0: entry[c] = r["close"]
                    pos[c] += amt
            # 卖出: 双乖离深正 + 大乖离不再增加(见顶)
            elif (big >= big_th and small >= small_th and big_stop_increase and pos[c] > 0):
                amt = pos[c]*batch; v = amt*r["close"]
                cash += v*(1-FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] -= amt
                if pos[c] < 1e-9: pos[c] = 0.0; entry[c] = None
            prev_big[c] = big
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
    print(f"载入 {len(codes)} 只; 大乖离(a20-a80)×小乖离(a5-a60) 阈值 5~50 两两组合")
    TR = 480
    ths = [5, 10, 15, 20, 25, 30, 35, 40, 45, 50]
    results = []
    for pool_size in (5, 10):
        for big_th in ths:
            for small_th in ths:
                for stop_pt in (0.0, 0.03):
                    tr = {c: data[c][:TR] for c in codes}
                    r = bt_pool(tr, pool_size, big_th, small_th, stop_pt)
                    results.append({"pool": pool_size, "big": big_th, "small": small_th,
                        "stop": stop_pt, "ret": r[0], "trades": r[1], "win": r[2], "dd": r[3]})
    results.sort(key=lambda x: -x["ret"])
    print(f"=== {len(results)} 组合(训练段) · TOP15 ===")
    print(f"{'池':>3} {'大乖离>':>6} {'小乖离>':>6} {'止损':>4} {'收益':>8} {'胜率':>6} {'回撤':>6} {'交易':>6}")
    for r in results[:15]:
        print(f"{r['pool']:>3} {r['big']:>6} {r['small']:>6} {r['stop']*100:>3.0f}% {r['ret']*100:>7.2f}% {r['win']*100:>5.1f}% {r['dd']*100:>5.1f}% {r['trades']:>6}")
    print("\n=== 前10组合 样本外(后40%) ===")
    for r in results[:10]:
        oos = {c: data[c][TR:] for c in codes}
        o = bt_pool(oos, r["pool"], r["big"], r["small"], r["stop"])
        print(f"池{r['pool']} 大乖离{r['big']} 小乖离{r['small']} 止损{r['stop']*100:.0f}% → 训练 {r['ret']*100:.2f}% | OOS {o[0]*100:.2f}% (胜率{o[2]*100:.0f}%, 回撤{o[3]*100:.1f}%)")

if __name__ == "__main__":
    main()
