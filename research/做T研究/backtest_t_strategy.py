# -*- coding: utf-8 -*-
"""
均值回归做T策略 · 回测框架 (30分钟斜率)
思路:
  1. 动量选强: 只做 a20>0 且动量排名靠前的 ETF
  2. 环境过滤: a20(5日线斜率) 背离大周期斜率(env_large) 足够大 → 可交易环境
  3. 买卖点: 环境内, 超快线a3 背离 快线a5 → 底背离分批买 / 顶背离分批卖
  4. 剔除: 环境失效(a20 转弱/跌破) → 清仓并停止开新仓
数据: 大池子/30分钟/*_30分斜率.csv (800根30分K线 + a3/a5/a20/a40/a60/a80/a120)
"""
import sys, math, csv
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DATA_DIR = Path(r"C:\Users\86134\Desktop\Dovish\research\斜率研究\大池子\30分钟")
FEE = 0.0002  # 双边费率(万2)

def load_all():
    etfs = {}
    for f in sorted(DATA_DIR.glob("*_30分斜率.csv")):
        code = f.name.split("_")[0]
        rows = []
        with open(f, encoding="utf-8-sig") as fh:
            rd = csv.DictReader(fh)
            for r in rd:
                try:
                    rows.append({
                        "date": r["date"], "close": float(r["close"]),
                        "a3": float(r["a3"]) if r["a3"] else None,
                        "a5": float(r["a5"]) if r["a5"] else None,
                        "a20": float(r["a20"]) if r["a20"] else None,
                        "a40": float(r["a40"]) if r["a40"] else None,
                        "a60": float(r["a60"]) if r["a60"] else None,
                        "a80": float(r["a80"]) if r["a80"] else None,
                        "a120": float(r["a120"]) if r["a120"] else None,
                    })
                except (ValueError, KeyError):
                    continue
        if len(rows) >= 200:
            etfs[code] = rows
    return etfs

LARGE = {"a40", "a60", "a80", "a120"}

def backtest(rows, env_min, env_div, large, buy_deg, sell_deg, batch):
    """单 ETF 状态机回测, 返回 (总收益, 交易次数, 胜率, 最大回撤, 持仓时间占比)"""
    cash, pos, cost = 1.0, 0.0, 0.0
    trades, wins = 0, 0
    entry_price = 0.0
    peak = 1.0
    max_dd = 0.0
    hold_bars = 0
    env_ok = False
    n = len(rows)
    for i, r in enumerate(rows):
        a3, a5, a20 = r["a3"], r["a5"], r["a20"]
        large_v = r.get(large)
        if a3 is None or a5 is None or a20 is None or large_v is None:
            continue
        # 1) 环境: a20 动量向上 + 背离大周期
        new_env = (a20 > env_min) and (a20 - large_v > env_div)
        # 2) 环境失效 → 清仓离场
        if env_ok and not new_env:
            if pos > 0:
                val = pos * r["close"]
                cash += val * (1 - FEE)
                cost += val * FEE
                # 记录该笔交易
                trades += 1
                if r["close"] > entry_price: wins += 1
                pos = 0.0
            env_ok = False
        env_ok = new_env if (env_ok or new_env) else env_ok
        if not env_ok:
            continue
        # 3) 环境内: 超快线背离买卖
        spread = a3 - a5
        if spread <= -buy_deg and pos < 1.0:
            # 底背离 → 分批买入
            amt = min(batch, 1.0 - pos)
            buy_val = amt * r["close"]
            if cash >= buy_val:
                cash -= buy_val * (1 + FEE)
                cost += buy_val * FEE
                if pos == 0: entry_price = r["close"]
                pos += amt
                hold_bars += 1
        elif spread >= sell_deg and pos > 0:
            # 顶背离 → 分批卖出
            amt = pos * batch
            val = amt * r["close"]
            cash += val * (1 - FEE)
            cost += val * FEE
            trades += 1
            if r["close"] > entry_price: wins += 1
            pos -= amt
            if pos < 1e-9: pos = 0.0
        if pos > 0: hold_bars += 1
        # 净值
        equity = cash + pos * r["close"]
        if equity > peak: peak = equity
        dd = (peak - equity) / peak
        if dd > max_dd: max_dd = dd
    # 期末清仓
    if pos > 0:
        val = pos * rows[-1]["close"]
        cash += val * (1 - FEE)
        cost += val * FEE
        trades += 1
        if rows[-1]["close"] > entry_price: wins += 1
        pos = 0.0
    ret = cash - 1.0
    win_rate = wins / trades if trades else 0.0
    hold_ratio = hold_bars / max(1, n)
    return ret, trades, win_rate, max_dd, hold_ratio

def main():
    etfs = load_all()
    print(f"载入 {len(etfs)} 只 ETF 30分斜率数据")
    # 动量预选: 按 a20 均值排名取前 60% 作为"强势池"
    mom = {}
    for code, rows in etfs.items():
        vals = [r["a20"] for r in rows if r["a20"] is not None]
        mom[code] = sum(vals) / len(vals) if vals else 0
    ranked = sorted(mom.items(), key=lambda x: -x[1])
    strong = [c for c, _ in ranked[: int(len(ranked) * 0.6)]]
    print(f"动量选强: 43 → {len(strong)} 只 (a20均值降序前60%): {strong[:10]}...")

    results = []
    for large in sorted(LARGE):
        for env_div in (0.5, 1.0, 2.0, 3.0):
            for buy_deg in (1.0, 2.0, 3.0, 4.0):
                for sell_deg in (1.0, 2.0, 3.0, 4.0):
                    rets, tts, wrs, dds = [], [], [], []
                    for code in strong:
                        r = backtest(etfs[code], 0.0, env_div, large, buy_deg, sell_deg, 0.25)
                        rets.append(r[0]); tts.append(r[1]); wrs.append(r[2]); dds.append(r[3])
                    mean_ret = sum(rets) / len(rets)
                    win_etf = sum(1 for x in rets if x > 0) / len(rets)
                    avg_win = sum(wrs) / len(wrs)
                    avg_dd = sum(dds) / len(dds)
                    total_trades = sum(tts)
                    results.append({
                        "large": large, "env_div": env_div, "buy": buy_deg, "sell": sell_deg,
                        "mean_ret": mean_ret, "win_etf": win_etf, "avg_win": avg_win,
                        "avg_dd": avg_dd, "trades": total_trades,
                    })
    results.sort(key=lambda x: -x["mean_ret"])
    print(f"\n=== 组合数: {len(results)} · 按平均收益排序 TOP15 ===")
    print(f"{'大周期':>6} {'env_div':>7} {'买入阈值':>6} {'卖出阈值':>6} {'平均收益':>8} {'盈利ETF%':>7} {'单笔胜率':>7} {'最大回撤':>7} {'总交易':>6}")
    for r in results[:15]:
        print(f"{r['large']:>6} {r['env_div']:>7.1f} {r['buy']:>6.1f} {r['sell']:>6.1f} {r['mean_ret']*100:>7.2f}% {r['win_etf']*100:>6.0f}% {r['avg_win']*100:>6.1f}% {r['avg_dd']*100:>6.1f}% {r['trades']:>6}")
    # 保存全部结果
    with open(DATA_DIR.parent / "回测结果_top.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0]))
        w.writeheader(); w.writerows(results[:50])
    print("\n前50组合已存 回测结果_top.csv")

if __name__ == "__main__":
    main()
