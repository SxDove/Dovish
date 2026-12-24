# -*- coding: utf-8 -*-
"""
咕咕嘎嘎3.1 实盘换仓问题复现与修复验证（盘中口径）

背景：3.1 实盘回测（2025-10-09~11-04）主线池 8 轮买卖全为半导体，
买入次日开盘即被 ATR 止损洗出（止损线=买入价下方3~4%，半导体次日低开即破），
而 gugu3_test.simulate 用收盘价判断触发 → 回测换手正常、实盘天天换仓。

本脚本：
  口径A = 原回测（收盘触发，close 判断）
  口径B = 盘中近似（low<=止损线触发，highest 用 high 更新）
修复矩阵（B 口径下）：
  k/trail 加宽：2.0/0.06 → 2.5/0.06 → 3.0/0.08
  买入保护期：买入后 hold_days 日内 S5 ATR 止损不生效（S0/D2/S1 仍生效）
  卖出冷却：卖出后 cooldown 日内禁买回同一只（防"卖飞又买回"打脸循环）
样本：42只×3年，信号日次日收盘买入、触发当日收盘卖出，无费用，样本内探索。
"""

from pathlib import Path
import pandas as pd
import numpy as np
from gugu3_test import load_all, atr_series, c1_a10_pos, c2_a20_grow

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 260)


def simulate2(df, buy_cond, sell_mods, atr, atr_k=2.0, atr_trail=0.06,
              hold_days=0, cooldown=0, intraday=True):
    """盘中口径状态机：买入=信号日次日收盘；卖出=触发当日收盘。
    intraday=True: low<=止损线即触发（实盘每分钟监控近似），highest 用 high 更新
    intraday=False: close<=止损线触发（原回测口径）
    hold_days: 买入后 N 日内 S5 不生效（保护期，D2/S0/S1 仍生效）
    cooldown: 卖出后 N 日内不再买入同一只
    返回 (收益, 交易次数, 平均持仓天数)"""
    pos = 0.0
    cash_mult = 1.0
    n_trades = 0
    buy_idx = -1
    highest = 0.0
    sold_day = -999
    hold_days_list = []
    for i in range(len(df)):
        if pos == 0.0:
            if i > 0 and bool(buy_cond.iloc[i - 1]) and not np.isnan(df["close"].iloc[i]) \
                    and (i - sold_day > cooldown):
                pos = df["close"].iloc[i]
                buy_idx = i
                highest = df["high"].iloc[i]
                n_trades += 1
        else:
            p = df["close"].iloc[i]
            gain = p / pos - 1
            days = i - buy_idx
            sell = False
            for s in sell_mods:
                if s == "S0_cond":
                    sell = sell or bool(df["a10"].iloc[i] <= 0 or df["a20"].iloc[i] <= 0)
                elif s == "S1_surge":
                    sell = sell or bool(df["ret"].iloc[i] >= 0.07)
                elif s == "D2_crash":
                    sell = sell or bool(df["a5_d"].iloc[i] < -20)
                elif s == "S5_atr":
                    if days > hold_days:  # 买入保护期：N 日内 S5 不生效
                        atr_v = atr.iloc[i]
                        stop = (max(highest - atr_k * atr_v, highest * (1 - atr_trail))
                                if not np.isnan(atr_v) else 0)
                        trig = (df["low"].iloc[i] <= stop) if intraday else (p <= stop)
                        sell = sell or bool(trig)
            if sell:
                cash_mult *= (1 + gain)
                hold_days_list.append(days)
                pos = 0.0
                sold_day = i
            else:
                highest = max(highest, df["high"].iloc[i])
    if pos != 0.0:  # 期末强平
        cash_mult *= (df["close"].iloc[-1] / pos)
        hold_days_list.append(len(df) - 1 - buy_idx)
    avg_hold = np.mean(hold_days_list) if hold_days_list else 0
    return cash_mult - 1, n_trades, avg_hold


def main():
    dfs = load_all()
    atrs = {c: atr_series(df) for c, df in dfs.items()}
    # 主线池打法：宽松C1C2 买入 × S0+S1+ATR+D2 卖出（实盘主线卖出集）
    buy = {c: c1_a10_pos(df) & c2_a20_grow(df) for c, df in dfs.items()}
    sell_mods = ["S0_cond", "S1_surge", "D2_crash", "S5_atr"]

    combos = [
        # (名称, intraday, k, trail, hold, cooldown)
        ("A  收盘 k2.0 t0.06（原回测口径）", False, 2.0, 0.06, 0, 0),
        ("B  盘中 k2.0 t0.06（实盘近似·现状）", True, 2.0, 0.06, 0, 0),
        ("B+ 盘中 k2.5 t0.06",               True, 2.5, 0.06, 0, 0),
        ("B+ 盘中 k3.0 t0.08",               True, 3.0, 0.08, 0, 0),
        ("B+ 盘中 k2.0 t0.06 hold2",         True, 2.0, 0.06, 2, 0),
        ("B+ 盘中 k2.5 t0.06 hold2",         True, 2.5, 0.06, 2, 0),
        ("B+ 盘中 k2.0 t0.06 cd3",           True, 2.0, 0.06, 0, 3),
        ("B+ 盘中 k2.5 t0.06 cd3",           True, 2.5, 0.06, 0, 3),
        ("B+ 盘中 k3.0 t0.08 cd3",           True, 3.0, 0.08, 0, 3),
        ("B+ 盘中 k2.5 t0.06 hold2 cd3",     True, 2.5, 0.06, 2, 3),
    ]
    print("=" * 120)
    print("咕咕嘎嘎3.1 换仓复现：宽松C1C2 × S0+S1+ATR+D2（42只三年样本，无费用）")
    print("=" * 120)
    print(f"{'组合':<30}{'平均收益':>9}{'胜42只':>7}{'总交易':>7}{'均持仓天':>9}")
    for name, intraday, k, trail, hold, cd in combos:
        rets, ntr, holds = [], [], []
        for c, df in dfs.items():
            r, n, h = simulate2(df, buy[c], sell_mods, atrs[c],
                                atr_k=k, atr_trail=trail, hold_days=hold,
                                cooldown=cd, intraday=intraday)
            rets.append(r)
            ntr.append(n)
            holds.append(h)
        print(f"{name:<30}{np.mean(rets)*100:>+8.2f}%"
              f"{int(np.sum(np.array(rets) > 0)):>5}/42"
              f"{int(np.sum(ntr)):>7}{np.mean(holds):>9.1f}")

    print("\n明细（盘中 k2.0 t0.06 现状 vs 推荐组合 k2.5 t0.06 hold2 cd3）:")
    print(f"{'code':<10}{'label':<10}{'持有':>8}{'A原口径':>9}{'B现状':>9}{'修复后':>9}{'交易2/1':>9}")
    for c, df in dfs.items():
        bh = df["close"].iloc[-1] / df["close"].iloc[0] - 1
        r0, n0, _ = simulate2(df, buy[c], sell_mods, atrs[c], intraday=False)
        r1, n1, _ = simulate2(df, buy[c], sell_mods, atrs[c], intraday=True)
        r2, n2, _ = simulate2(df, buy[c], sell_mods, atrs[c], atr_k=2.5,
                              hold_days=2, cooldown=3, intraday=True)
        print(f"{c:<10}{df['label'].iloc[0]:<10}{bh*100:>+7.2f}%{r0*100:>+8.2f}%"
              f"{r1*100:>+8.2f}%{r2*100:>+8.2f}%{int(n2)}/{int(n1)}")


if __name__ == "__main__":
    main()
