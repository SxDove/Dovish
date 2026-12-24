# -*- coding: utf-8 -*-
"""
均值回归做T v7: 快线乖离率买卖点对比 (用户指定)
买卖点 = 快线a5 对 大周期日线(a40=10日/a60=15日/a80=20日/a120=30日) 的乖离率
  买入: a5 - aX <= -buy_bias   (快线大幅低于大周期 = 回调深)
  卖出: a5 - aX >=  sell_bias  (快线大幅高于大周期 = 涨过头)
对比 4 个大周期谁最优; 选池不变(a80>0 + a40前N)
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

PERIODS = {"a40": "10日线", "a60": "15日线", "a80": "20日线", "a120": "30日线"}

def bt_pool(rows_all, pool_size, sig, buy_bias, sell_bias, stop_pt, use_zone, batch=0.25, max_pos=0.8):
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
            a5, a20, ax = r["a5"], r["a20"], r[sig]
            if None in (a5, a20, ax): continue
            if pos[c] > 0 and a20 < -1.0:
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] = 0.0; entry[c] = None
            if pos[c] > 0 and entry[c] is not None and r["close"] < entry[c]*(1-stop_pt):
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                pos[c] = 0.0; entry[c] = None
            if c not in pool: continue
            bias = a5 - ax          # 快线对大周期乖离
            zone_ok = (not use_zone) or (a20 - r["a80"] <= -2.0) or (pos[c] > 0)
            if bias <= -buy_bias and zone_ok and pos[c] < max_pos:
                amt = min(batch, max_pos - pos[c]); v = amt*r["close"]
                if cash >= v:
                    cash -= v*(1+FEE)
                    if pos[c] == 0: entry[c] = r["close"]
                    pos[c] += amt
            elif bias >= sell_bias and pos[c] > 0:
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
    print(f"载入 {len(codes)} 只; 对比买卖点大周期: 10/15/20/30日线乖离率")
    TR = 480
    results = []
    for sig in PERIODS:
        for pool_size in (5, 10):
            for buy_bias in (1.0, 2.0, 3.0, 4.0):
                for sell_bias in (1.0, 2.0, 3.0, 4.0):
                    for stop_pt in (0.0, 0.03):
                        for use_zone in (False, True):
                            tr = {c: data[c][:TR] for c in codes}
                            r = bt_pool(tr, pool_size, sig, buy_bias, sell_bias, stop_pt, use_zone)
                            results.append({"sig": sig, "pool": pool_size, "buy": buy_bias, "sell": sell_bias,
                                "stop": stop_pt, "zone": use_zone, "ret": r[0], "trades": r[1], "win": r[2], "dd": r[3]})
    results.sort(key=lambda x: -x["ret"])
    print(f"=== {len(results)} 组合(训练段) · 按大周期分组 TOP3 ===")
    for sig in PERIODS:
        print(f"\n--- 买卖点基于 {PERIODS[sig]}({sig}) 乖离率 TOP3 ---")
        for r in [x for x in results if x["sig"] == sig][:3]:
            print(f"  池{r['pool']} 买乖离{r['buy']} 卖乖离{r['sell']} 止损{r['stop']*100:.0f}% 区间门{int(r['zone'])} → 训练 {r['ret']*100:7.2f}% 胜率{r['win']*100:.0f}% 回撤{r['dd']*100:.1f}% 交易{r['trades']}")
    print("\n=== 各周期最佳(训练段) + 样本外验证 ===")
    print(f"{'周期':>6} {'池':>3} {'买':>4} {'卖':>4} {'止损':>4} {'区间门':>4} {'训练':>8} {'OOS':>8} {'OOS胜率':>7} {'OOS回撤':>7}")
    for sig in PERIODS:
        best = max([x for x in results if x["sig"] == sig], key=lambda x: x["ret"])
        oos = {c: data[c][TR:] for c in codes}
        o = bt_pool(oos, best["pool"], sig, best["buy"], best["sell"], best["stop"], best["zone"])
        print(f"{PERIODS[sig]:>6} {best['pool']:>3} {best['buy']:>4.1f} {best['sell']:>4.1f} {best['stop']*100:>3.0f}% {int(best['zone']):>5} {best['ret']*100:>7.2f}% {o[0]*100:>7.2f}% {o[2]*100:>6.0f}% {o[3]*100:>6.1f}%")

if __name__ == "__main__":
    main()
