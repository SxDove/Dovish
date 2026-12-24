# -*- coding: utf-8 -*-
"""
均值回归做T v5: 轮动选池 (斜率打法大全 E族)
选池规则 (用户指定):
  池 = 20日线斜率>0 (a80>0) 且 10日线斜率(a40) 前10强   → 操作池
环境内交易逻辑沿用 v4:
  环境: a20>env_min 且 a20-a40>env_div 且 a40>large_min
  买: a3-a5<=-buy_deg 且 a20上升; 分批0.2, 上限0.8
  卖: a3-a5>=sell_deg 分批
  止损: 单笔3% / a20<-1°
数据: 30分钟斜率, 800根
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
                    "a80": float(r["a80"]) if r["a80"] else None,
                    "a120": float(r["a120"]) if r["a120"] else None})
            except (ValueError, KeyError): pass
    return rows

def bt_pool(rows_all, pool_size, env_min, env_div, large_min, buy_deg, sell_deg, stop, stop_pt,
            batch=0.2, max_pos=0.8, ret_log=None):
    """多标的轮动池回测. 每根K线: 池=a80>0 且 a40前N强; 只交易池内标的."""
    codes = list(rows_all)
    # 按日期对齐: 取每个标的的行数最小值, 简化: 用全部行(每标的一样长)
    n = min(len(rows_all[c]) for c in codes)
    pos = {c: 0.0 for c in codes}
    entry = {c: None for c in codes}
    cash = 1.0
    trades, wins = 0, 0
    prev_a20 = {c: None for c in codes}
    peak, maxdd = 1.0, 0.0
    for i in range(n):
        # 1) 计算当前池
        qual = []
        for c in codes:
            r = rows_all[c][i]
            a40, a80 = r["a40"], r["a80"]
            if a40 is not None and a80 is not None and a80 > 0:
                qual.append((a40, c))
        qual.sort(reverse=True)
        pool = set(c for _, c in qual[:pool_size])
        # 2) 逐标的交易
        for c in codes:
            r = rows_all[c][i]
            a3, a5, a20 = r["a3"], r["a5"], r["a20"]
            a40, a80 = r["a40"], r["a80"]
            if a3 is None or a5 is None or a20 is None or a40 is None or a80 is None:
                prev_a20[c] = a20; continue
            rising = (prev_a20[c] is not None) and (a20 > prev_a20[c])
            # 止损
            if pos[c] > 0 and a20 < stop:
                v = pos[c] * r["close"]; cash += v * (1 - FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] = 0.0; entry[c] = None
            if pos[c] > 0 and entry[c] is not None and r["close"] < entry[c] * (1 - stop_pt):
                v = pos[c] * r["close"]; cash += v * (1 - FEE); trades += 1
                pos[c] = 0.0; entry[c] = None
            # 不在池内 → 只允许减仓(顶背离卖), 不允许买
            in_pool = c in pool
            env = in_pool and (a20 > env_min) and (a20 - a40 > env_div) and (a40 > large_min)
            sp = a3 - a5
            if env:
                if sp <= -buy_deg and rising and pos[c] < max_pos:
                    amt = min(batch, max_pos - pos[c]); v = amt * r["close"]
                    if cash >= v:
                        cash -= v * (1 + FEE)
                        if pos[c] == 0: entry[c] = r["close"]
                        pos[c] += amt
                elif sp >= sell_deg and pos[c] > 0:
                    amt = pos[c] * batch; v = amt * r["close"]
                    cash += v * (1 - FEE); trades += 1
                    if entry[c] is not None and r["close"] > entry[c]: wins += 1
                    pos[c] -= amt
                    if pos[c] < 1e-9: pos[c] = 0.0; entry[c] = None
            elif pos[c] > 0 and sp >= sell_deg:
                amt = pos[c] * batch; v = amt * r["close"]
                cash += v * (1 - FEE); trades += 1
                if entry[c] is not None and r["close"] > entry[c]: wins += 1
                pos[c] -= amt
                if pos[c] < 1e-9: pos[c] = 0.0; entry[c] = None
            prev_a20[c] = a20
        eq = cash + sum(pos[c] * rows_all[c][i]["close"] for c in codes)
        peak = max(peak, eq); maxdd = max(maxdd, (peak - eq) / peak)
    # 期末清仓
    for c in codes:
        if pos[c] > 0:
            v = pos[c] * rows_all[c][n-1]["close"]; cash += v * (1 - FEE); trades += 1
            if entry[c] is not None and rows_all[c][n-1]["close"] > entry[c]: wins += 1
            pos[c] = 0.0
    return cash - 1, trades, (wins / trades if trades else 0), maxdd

def main():
    codes = [f.name.split("_")[0] for f in sorted(DATA_DIR.glob("*.csv"))]
    data = {c: load(c) for c in codes}
    print(f"载入 {len(codes)} 只")

    TR = 480
    def slice_data(start, end=None):
        return {c: data[c][start:end] for c in codes}
    results = []
    for pool_size in (5, 10, 15):
        for env_min in (0.0, 0.5, 1.0):
            for env_div in (0.5, 1.0):
                for large_min in (0.5, 1.0, 2.0):
                    for buy_deg in (1.0, 2.0, 3.0):
                        for sell_deg in (1.0, 2.0, 3.0):
                            for stop_pt in (0.0, 0.03):
                                r = bt_pool(slice_data(0, TR), pool_size, env_min, env_div, large_min, buy_deg, sell_deg, -1.0, stop_pt)
                                results.append({"pool": pool_size, "env_min": env_min, "env_div": env_div,
                                    "large_min": large_min, "buy": buy_deg, "sell": sell_deg, "stop_pt": stop_pt,
                                    "ret": r[0], "trades": r[1], "win": r[2], "dd": r[3]})
    results.sort(key=lambda x: -x["ret"])
    print(f"=== {len(results)} 组合(训练段前60%) · TOP15 ===")
    print(f"{'池N':>4} {'envmin':>6} {'envdiv':>6} {'大周期>':>6} {'买':>3} {'卖':>3} {'止损%':>5} {'收益':>8} {'胜率':>6} {'回撤':>6} {'交易':>6}")
    for r in results[:15]:
        print(f"{r['pool']:>4} {r['env_min']:>6.1f} {r['env_div']:>6.1f} {r['large_min']:>6.1f} {r['buy']:>3.0f} {r['sell']:>3.1f} "
              f"{r['stop_pt']*100:>5.0f} {r['ret']*100:>7.2f}% {r['win']*100:>5.1f}% {r['dd']*100:>5.1f}% {r['trades']:>6}")
    # 前10组合做样本外验证
    print("\n=== 前10组合 样本外(后40%) ===")
    for r in results[:10]:
        oos = bt_pool(slice_data(TR), r["pool"], r["env_min"], r["env_div"], r["large_min"], r["buy"], r["sell"], -1.0, r["stop_pt"])
        print(f"池{r['pool']} envmin={r['env_min']} envdiv={r['env_div']} 大>={r['large_min']} 买{r['buy']} 卖{r['sell']} 止损{r['stop_pt']*100:.0f}% → 训练 {r['ret']*100:.2f}% | 样本外 {oos[0]*100:.2f}% (胜率{oos[2]*100:.0f}%, 回撤{oos[3]*100:.1f}%)")

if __name__ == "__main__":
    main()
