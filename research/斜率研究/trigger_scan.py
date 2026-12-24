# -*- coding: utf-8 -*-
"""
触发器扫描（回答：斜率不是触发器，什么才是？）

背景：fwd1 IC≈0 —— 斜率是趋势确认器，不是次日择时器。策略缺"触发器"：
什么时候切入。候选触发器全部是"价格事件"（吃别人的止损单）：

  E1 单日跌≥2%      —— 暴跌后修复（止损盘/恐慌盘被扫）
  E2 单日跌≥3%      —— 深跌后修复
  E3 盘中跌≥2%收红  —— 恐慌砸出低点但当日收回（下影企稳，止损单被接走）
  E4 低开高走       —— 隔夜恐慌 → 当日收复
  E5 Spring破位收回 —— 跌破MA20后次日内收回（威科夫弹簧，支撑位扫止损）

统计事件日次日起 fwd1/fwd3/fwd5 平均收益 vs 全样本基准（超额）。
样本：42只ETF×3年（复用 *_三年斜率.csv），样本内探索。
"""

from pathlib import Path
import pandas as pd
import numpy as np
from gugu3_test import load_all

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 260)


def main():
    dfs = load_all()
    for d in dfs.values():
        d["ma20"] = d["close"].rolling(20).mean()
        d["prev_close"] = d["close"].shift(1)

    # 全样本基准（每只：全部样本日的 fwd 均值）
    base = {}
    for k in (1, 3, 5):
        allv = pd.concat([d[f"fwd{k}"] for d in dfs.values()]).dropna()
        base[k] = allv.mean()
    print("全样本基准 fwd1/3/5 = "
          + " / ".join(f"+{base[k]*100:.2f}%" if base[k] > 0 else f"{base[k]*100:.2f}%"
                       for k in (1, 3, 5)))
    print()

    events = {
        "E1 单日跌≥2%":      lambda d: d["ret"] <= -0.02,
        "E2 单日跌≥3%":      lambda d: d["ret"] <= -0.03,
        "E3 盘中跌≥2%收红":   lambda d: (d["low"] / d["prev_close"] - 1 <= -0.02)
                                & (d["close"] > d["prev_close"]),
        "E4 低开高走":        lambda d: (d["open"] < d["prev_close"])
                                & (d["close"] > d["prev_close"]) & (d["ret"] > 0),
        "E5 Spring破位收回":  lambda d: (d["close"].shift(1) < d["ma20"].shift(1))
                                & (d["close"] > d["ma20"]) & (d["ret"] > 0),
    }

    print(f"{'触发器':<16}{'事件数':>6}" + "".join(f"{'fwd'}{k:>9}" for k in (1, 3, 5))
          + "".join(f"{'超'}{k:>8}" for k in (1, 3, 5)) + f"{'胜率fwd5':>9}")
    for name, fn in events.items():
        rows = []
        for c, d in dfs.items():
            rows.append(d[fn(d)])
        ev = pd.concat(rows)
        if len(ev) == 0:
            print(f"{name:<16}    0  （无事件）")
            continue
        f1, f3, f5 = ev["fwd1"].mean(), ev["fwd3"].mean(), ev["fwd5"].mean()
        win5 = (ev["fwd5"] > 0).mean()
        print(f"{name:<16}{len(ev):>6}"
              + "".join(f"{v*100:>+8.2f}%" for v in (f1, f3, f5))
              + "".join(f"{(v - base[k])*100:>+7.2f}%" for k, v in ((1, f1), (3, f3), (5, f5)))
              + f"{win5*100:>8.1f}%")

    print("\nE3 命中样例（前6条）：")
    shown = 0
    for c, d in dfs.items():
        m = (d["low"] / d["prev_close"] - 1 <= -0.02) & (d["close"] > d["prev_close"])
        for _, r in d[m].head(3).iterrows():
            if shown >= 6:
                break
            print(f"  {c} {r['date'].strftime('%Y-%m-%d')} 当日{r['ret']*100:+.1f}% "
                  f"fwd1={r['fwd1']*100:+.1f}% fwd3={r['fwd3']*100:+.1f}% fwd5={r['fwd5']*100:+.1f}%")
            shown += 1
        if shown >= 6:
            break


if __name__ == "__main__":
    main()
