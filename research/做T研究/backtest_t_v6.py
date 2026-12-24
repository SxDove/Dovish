# -*- coding: utf-8 -*-
"""
均值回归做T v6: 5日/20日乖离率操作区间 (用户修正)
用户定义:
  选池     = 20日线斜率>0 (a80>0) 且 10日线斜率(a40) 前N强
  操作区间 = 5日线斜率(a20) 对 20日线斜率(a80) 的乖离率 bias = a20 - a80
             乖离率大且5日线向下 (bias <= -buy_bias) → 买入操作点
             乖离率向上          (bias >=  sell_bias) → 卖出操作区间
  不做市场择时 (无大盘闸门/大周期度数门槛)
  执行     = 区间内用超快线a3/快线a5背离找具体买卖点 (可选)
  风控     = 单笔止损 + 趋势止损(a20<-1)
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
                    "a80": float(r["a80"]) if r["a80"] else None})
            except (ValueError, KeyError): pass
    return rows

def bt_pool(rows_all, pool_size, buy_bias, sell_bias, buy_deg, sell_deg, stop_pt,
            batch=0.25, max_pos=0.8):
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
            a3, a5, a20, a40, a80 = r["a3"], r["a5"], r["a20"], r["a40"], r["a80"]
            if None in (a3, a5, a20, a40, a80): continue
            # 止损
            if pos[c] > 0 and a20 < -1.0:
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] = 0.0; entry[c] = None
            if pos[c] > 0 and entry[c] is not None and r["close"] < entry[c]*(1-stop_pt):
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                pos[c] = 0.0; entry[c] = None
            if c not in pool: continue
            bias = a20 - a80
            sp = a3 - a5
            # 买入操作点: 乖离率大且5日线向下
            if bias <= -buy_bias and (buy_deg == 0 or sp <= -buy_deg) and pos[c] < max_pos:
                amt = min(batch, max_pos - pos[c]); v = amt*r["close"]
                if cash >= v:
                    cash -= v*(1+FEE)
                    if pos[c] == 0: entry[c] = r["close"]
                    pos[c] += amt
            # 卖出操作区间: 乖离率向上
            elif bias >= sell_bias and (sell_deg == 0 or sp >= sell_deg) and pos[c] > 0:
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
    print(f"载入 {len(codes)} 只; 选池=20日线>0 + 10日线前N")
    TR = 480
    results = []
    for pool_size in (5, 10, 15):
        for buy_bias in (1.0, 2.0, 3.0, 4.0):
            for sell_bias in (1.0, 2.0, 3.0, 4.0):
                for buy_deg in (0.0, 1.0, 3.0):
                    for sell_deg in (0.0, 1.0, 3.0):
                        for stop_pt in (0.0, 0.03):
                            tr = {c: data[c][:TR] for c in codes}
                            r = bt_pool(tr, pool_size, buy_bias, sell_bias, buy_deg, sell_deg, stop_pt)
                            results.append({"pool": pool_size, "buy_bias": buy_bias, "sell_bias": sell_bias,
                                "buy_deg": buy_deg, "sell_deg": sell_deg, "stop_pt": stop_pt,
                                "ret": r[0], "trades": r[1], "win": r[2], "dd": r[3]})
    results.sort(key=lambda x: -x["ret"])
    print(f"=== {len(results)} 组合(训练段) · TOP15 ===")
    print(f"{'池N':>4} {'买乖离':>6} {'卖乖离':>6} {'买a3':>5} {'卖a3':>5} {'止损%':>5} {'收益':>8} {'胜率':>6} {'回撤':>6} {'交易':>6}")
    for r in results[:15]:
        print(f"{r['pool']:>4} {r['buy_bias']:>6.1f} {r['sell_bias']:>6.1f} {r['buy_deg']:>5.1f} {r['sell_deg']:>5.1f} "
              f"{r['stop_pt']*100:>5.0f} {r['ret']*100:>7.2f}% {r['win']*100:>5.1f}% {r['dd']*100:>5.1f}% {r['trades']:>6}")
    print("\n=== 前10组合 样本外(后40%) ===")
    for r in results[:10]:
        oos = {c: data[c][TR:] for c in codes}
        o = bt_pool(oos, r["pool"], r["buy_bias"], r["sell_bias"], r["buy_deg"], r["sell_deg"], r["stop_pt"])
        print(f"池{r['pool']} 买乖离{r['buy_bias']} 卖乖离{r['sell_bias']} 买a3{r['buy_deg']} 卖a3{r['sell_deg']} 止损{r['stop_pt']*100:.0f}% → 训练 {r['ret']*100:.2f}% | OOS {o[0]*100:.2f}% (胜率{o[2]*100:.0f}%, 回撤{o[3]*100:.1f}%)")

if __name__ == "__main__":
    main()
