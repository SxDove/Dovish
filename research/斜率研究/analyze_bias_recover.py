# -*- coding: utf-8 -*-
"""
乖离率企稳事件研究 — C3「5日斜率企稳」的 BIAS 类比（回答：乖离率版企稳测过吗？）

C3 定义：近5日 A5 趋势向下 + 今日 A5 > 昨日 A5（回升）
BIAS 版：近5日 BIAS10 从峰值回落 ≥ X%（回调）+ 今日 BIAS10 > 昨日 BIAS10（企稳）
          ± 趋势过滤（A20>0，C3 的同款"趋势内回调"语境）

对照：既有结论里超卖静态买入（BIAS10<-5% 直接买）fwd5 +0.02%、次日 -2.45% ——
      企稳确认能否滤掉下跌惯性？本脚本回答。

口径：收盘价、无费用、42只×3年样本内探索。
"""

from pathlib import Path
import pandas as pd
import numpy as np
from analyze_bias_cross import load_all

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 260)


def bias_recover(d, fall=1.0, span=5, need_trend=True, bias="bias10"):
    """回调企稳：近span日峰 - 今日 >= fall（回落X%） & 今日 > 昨日（回升第一天）"""
    peak = d[bias].rolling(span, min_periods=span).max().shift(1)  # 不含今日的前span日峰
    fell = (peak - d[bias]) >= fall
    up = d[bias] > d[bias].shift(1)
    sig = fell & up
    if need_trend:
        sig = sig & (d["a20"] > 0)
    return sig


def main():
    dfs = load_all()
    # 全样本基准
    base = {k: pd.concat([d[f"fwd{k}"] for d in dfs.values()]).dropna().mean()
            for k in (3, 5, 10)}
    print("=" * 100)
    print("乖离率企稳事件研究（回落峰值≥X% 且 今日BIAS10回升）")
    print("=" * 100)
    print(f"全样本基准: fwd3 {base[3]*100:+.2f}%  "
          f"fwd5 {base[5]*100:+.2f}%  fwd10 {base[10]*100:+.2f}%")
    print("-" * 100)
    print(f"{'变体':<34}{'事件数':>6}{'fwd3':>8}{'fwd5':>8}{'fwd10':>8}"
          f"{'超额5':>8}{'超额10':>8}{'胜率5':>7}")
    variants = []
    for fall in (0.5, 1.0, 2.0, 3.0):
        for trend in (False, True):
            name = f"回落{fall}% {'+A20>0' if trend else '(无趋势过滤)'}"
            ev = pd.concat([d[bias_recover(d, fall, need_trend=trend)] for d in dfs.values()])
            if len(ev) < 20:
                print(f"{name:<34}{len(ev):>6}  样本不足")
                continue
            row = (f"{name:<34}{len(ev):>6}"
                   + "".join(f"{ev[f'fwd{k}'].mean()*100:>+8.2f}%" for k in (3, 5, 10))
                   + f"{ (ev['fwd5'].mean()-base[5])*100:>+8.2f}%"
                   + f"{ (ev['fwd10'].mean()-base[10])*100:>+8.2f}%"
                   + f"{ (ev['fwd5']>0).mean()*100:>6.0f}%")
            print(row)
    # 对照：静态超卖（既有结论复核）
    ev = pd.concat([d[d["bias10"] < -5] for d in dfs.values()])
    print(f"{'对照 静态超卖BIAS10<-5%':<34}{len(ev):>6}"
          + "".join(f"{ev[f'fwd{k}'].mean()*100:>+8.2f}%" for k in (3, 5, 10))
          + f"{'':>8}{'':>8}{ (ev['fwd5']>0).mean()*100:>6.0f}%")


if __name__ == "__main__":
    main()
