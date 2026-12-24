# -*- coding: utf-8 -*-
"""
均值回归做T v2: 环境过滤强化版
v1 教训: 手续费28%拖累 + 环境过滤弱拦不住转弱票 + 深背离买在下跌中继
v2 改进:
  1. 动量选强: 用"最近60根"a20均值排名(而非全窗口), 只取前50%
  2. 环境: a20>env_min 且 a20-large>env_div 且 large>0 (大周期也必须向上)
  3. 买入: 环境内 a3-a5 <= -buy_deg 分批买 (跌了就加)
  4. 卖出: a3-a5 >= sell_deg 分批卖 (更快止盈)
  5. 清仓: 只有 a20 < 0 (真正转弱) 才清仓离场; 仅env_div失效则只停止新买
"""
import sys, csv
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DATA_DIR = Path(r"C:\Users\86134\Desktop\Dovish\research\斜率研究\大池子\30分钟")
FEE = 0.0002

def load_all():
    etfs = {}
    for f in sorted(DATA_DIR.glob("*.csv")):
        code = f.name.split("_")[0]
        rows = []
        with open(f, encoding="utf-8-sig") as fh:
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
        if len(rows) >= 200:
            etfs[code] = rows
    return etfs

LARGE = ["a40", "a60", "a80", "a120"]

def backtest(rows, env_min, env_div, large, buy_deg, sell_deg, batch=0.25):
    cash, pos, entry = 1.0, 0.0, 0.0
    trades, wins = 0, 0
    peak, maxdd = 1.0, 0.0
    env = False
    for r in rows:
        a3, a5, a20 = r["a3"], r["a5"], r["a20"]
        lv = r[large]
        if a3 is None or a5 is None or a20 is None or lv is None: continue
        new_env = (a20 > env_min) and (a20 - lv > env_div) and (lv > 0)
        # 硬转弱(跌破0)才清仓
        if pos > 0 and a20 < 0:
            val = pos * r["close"]; cash += val * (1 - FEE); trades += 1
            if r["close"] > entry: wins += 1
            pos = 0.0
            env = False
        if not new_env:
            env = False
            continue
        env = True
        sp = a3 - a5
        if sp <= -buy_deg and pos < 1.0:
            amt = min(batch, 1.0 - pos); v = amt * r["close"]
            if cash >= v:
                cash -= v * (1 + FEE)
                if pos == 0: entry = r["close"]
                pos += amt
        elif sp >= sell_deg and pos > 0:
            amt = pos * batch; v = amt * r["close"]
            cash += v * (1 - FEE); trades += 1
            if r["close"] > entry: wins += 1
            pos -= amt
            if pos < 1e-9: pos = 0.0
        eq = cash + pos * r["close"]
        peak = max(peak, eq); maxdd = max(maxdd, (peak - eq) / peak)
    if pos > 0:
        v = pos * rows[-1]["close"]; cash += v * (1 - FEE); trades += 1
        if rows[-1]["close"] > entry: wins += 1
    return cash - 1, trades, (wins / trades if trades else 0), maxdd

def main():
    etfs = load_all()
    print(f"载入 {len(etfs)} 只")
    # 最近60根 a20 均值 = 近期动量
    mom = {}
    for c, rows in etfs.items():
        vals = [r["a20"] for r in rows[-60:] if r["a20"] is not None]
        mom[c] = sum(vals) / len(vals) if vals else 0
    strong = [c for c, _ in sorted(mom.items(), key=lambda x: -x[1])[: int(len(etfs) * 0.5)]]
    print(f"近期动量选强 → {len(strong)} 只: {strong}")

    results = []
    for large in LARGE:
        for env_min in (0.5, 1.0, 2.0):
            for env_div in (0.5, 1.0, 2.0):
                for buy_deg in (1.0, 2.0, 3.0):
                    for sell_deg in (0.5, 1.0, 2.0, 3.0):
                        rets, tts, wrs, dds = [], [], [], []
                        for c in strong:
                            r = backtest(etfs[c], env_min, env_div, large, buy_deg, sell_deg)
                            rets.append(r[0]); tts.append(r[1]); wrs.append(r[2]); dds.append(r[3])
                        mean = sum(rets) / len(rets)
                        results.append({"large": large, "env_min": env_min, "env_div": env_div,
                            "buy": buy_deg, "sell": sell_deg, "mean_ret": mean,
                            "win_etf": sum(1 for x in rets if x > 0) / len(rets),
                            "avg_win": sum(wrs) / len(wrs), "avg_dd": sum(dds) / len(dds),
                            "trades": sum(tts)})
    results.sort(key=lambda x: -x["mean_ret"])
    print(f"\n=== {len(results)} 组合 · TOP15 ===")
    print(f"{'大周期':>6} {'envmin':>6} {'envdiv':>6} {'买':>3} {'卖':>3} {'平均收益':>8} {'盈利ETF':>7} {'胜率':>6} {'回撤':>6} {'交易':>6}")
    for r in results[:15]:
        print(f"{r['large']:>6} {r['env_min']:>6.1f} {r['env_div']:>6.1f} {r['buy']:>3.0f} {r['sell']:>3.1f} "
              f"{r['mean_ret']*100:>7.2f}% {r['win_etf']*100:>6.0f}% {r['avg_win']*100:>5.1f}% {r['avg_dd']*100:>5.1f}% {r['trades']:>6}")
    with open(DATA_DIR.parent / "回测v2_top.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0]))
        w.writeheader(); w.writerows(results[:50])
    print("已存 回测v2_top.csv")

if __name__ == "__main__":
    main()
