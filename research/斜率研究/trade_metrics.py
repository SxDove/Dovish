# -*- coding: utf-8 -*-
"""
交易级胜率 / 盈亏比分析 — 42只×3年，每个打法按交易段统计。

口径与 analyze_strategies.py 完全一致（收盘价、次日生效、无费用）：
持仓 = make_pos(df).shift(1)，交易段 = 持仓 0→1 开仓、1→0 平仓，段收益 = 段内日收益连乘。
盈亏比 = 平均盈利段收益 / |平均亏损段收益|。

用法：unset http_proxy https_proxy all_proxy && cd 斜率研究 && PYTHONIOENCODING=utf-8 ../../backend/.venv/Scripts/python trade_metrics.py
"""

from pathlib import Path
import pandas as pd
import numpy as np

from analyze_strategies import load_all

HERE = Path(__file__).resolve().parent


def make_pos(d, name):
    """与 analyze_strategies.py 各 s_* 闭包等价的持仓信号函数（当日信号，次日生效）。"""
    a5, a10, a20 = d["a5"], d["a10"], d["a20"]
    if name == "T1基础锁仓":
        return ((a10 > 0) & (a20 > 0)).astype(float)
    if name == "T2锁仓+减半":
        p = ((a10 > 0) & (a20 > 0)).astype(float)
        p[a5 > 60] = 0.5
        return p
    if name == "T3锁仓+加仓":
        p = ((a10 > 0) & (a20 > 0)).astype(float)
        p[d["up3"]] = p[d["up3"]] * 1.5
        return p
    if name == "T4移动止盈":
        peak = a5.cummax()
        p = ((a10 > 0) & (a20 > 0)).astype(float)
        p[a5 < peak - 20] = 0
        return p
    if name == "T5排列锁仓":
        return d["bull_align"].astype(float)
    if name == "T6斜率通道":
        low20 = d["a5"].rolling(20).min().shift(1)  # 排除当日，前20日最低
        p = ((a10 > 0) & (a20 > 0)).astype(float)
        p[a5 < low20] = 0
        return p
    if name == "T7分级仓位":
        return pd.Series(np.where(a5 > 40, 1.0, np.where(a5 > 20, 0.5,
                          np.where(a5 > 0, 0.25, 0.0))), index=d.index)
    if name == "B2零轴回踩":
        cross0 = (a5 > 0) & (a5.shift(1) <= 0)
        p = pd.Series(0.0, index=d.index)
        p[cross0 & (a10 > 0)] = 1.0
        p[(a10 <= 0) | (a20 <= 0)] = 0.0
        return p
    if name == "B3金叉确认":
        gold = (a5 > d["a10"]) & (a5.shift(1) <= d["a10"].shift(1))
        p = pd.Series(0.0, index=d.index)
        p[gold & (a20 > 0)] = 1.0
        p[(a10 <= 0) | (a20 <= 0)] = 0.0
        return p
    if name == "H1超跌反弹":
        buy = (a5 < -45) & (a20 > 0)
        return _stateful(a5, buy, a5 > 0)
    if name == "H3斜率网格":
        return _stateful(a5, a5 < -20, a5 > 20)
    if name == "D1斜率止损":
        p = ((a10 > 0) & (a20 > 0)).astype(float)
        p[a5 < -30] = 0
        return p
    if name == "D2加速止损":
        p = ((a10 > 0) & (a20 > 0)).astype(float)
        p[d["a5_d"] < -20] = 0
        return p
    if name == "D3顶背离减仓":
        price_hi = d["close"] == d["close"].rolling(20).max()
        p = ((a10 > 0) & (a20 > 0)).astype(float)
        p[price_hi & (a5 < d["a5"].shift(20))] = 0.5
        return p
    if name == "F1锁仓+量能":
        vol_ok = d["volume"] > d["volume"].rolling(5).mean()
        return (((a10 > 0) & (a20 > 0)) & vol_ok).astype(float)
    if name == "宽松C1C2×S0":
        p = ((a10 > 0) & ((a20 > 0) | (d["a20"].diff(1) > 0) & (d["a20"].diff(2) > 0) & (a5 > 0))).astype(float)
        p[(a10 <= 0) | (a20 <= 0)] = 0.0
        return p
    raise ValueError(name)


def _stateful(a5, buy, sell):
    p = pd.Series(0.0, index=a5.index)
    holding = False
    for i in range(len(a5)):
        if holding:
            if sell.iloc[i]:
                holding = False
        else:
            if buy.iloc[i]:
                holding = True
        p.iloc[i] = 1.0 if holding else 0.0
    return p


def trades_of(pos_eff, ret):
    """持仓序列 pos_eff（已 shift）→ 交易段列表 [(天数, 段收益)]。"""
    segs = []
    in_hold = False
    start = None
    for i in range(len(pos_eff)):
        holding = pos_eff.iloc[i] > 0
        if holding and not in_hold:
            in_hold, start = True, i
        if in_hold and not holding:
            segs.append((i - start, float((1 + ret.iloc[start:i]).prod()) - 1))
            in_hold = False
    if in_hold:
        segs.append((len(pos_eff) - start, float((1 + ret.iloc[start:]).prod()) - 1))
    return segs


def main():
    dfs = load_all()
    NAMES = ["T1基础锁仓", "T2锁仓+减半", "T3锁仓+加仓", "T4移动止盈", "T5排列锁仓",
             "T6斜率通道", "T7分级仓位", "B2零轴回踩", "B3金叉确认", "H1超跌反弹",
             "H3斜率网格", "D1斜率止损", "D2加速止损", "D3顶背离减仓", "F1锁仓+量能",
             "宽松C1C2×S0"]
    rows = []
    for name in NAMES:
        all_segs = []
        rets_avg = []
        for c, d in dfs.items():
            pos = make_pos(d, name).shift(1).fillna(0).clip(0, 2)  # 上限2：允许 T3 的 1.5 倍加仓真实生效
            segs = trades_of(pos, d["ret"].fillna(0))
            all_segs.extend(segs)
            rets_avg.append(float((1 + d["ret"].fillna(0) * pos).prod()) - 1)
        if not all_segs:
            continue
        wins = [r for _, r in all_segs if r > 0]
        losses = [r for _, r in all_segs if r <= 0]
        n = len(all_segs)
        win_rate = len(wins) / n
        avg_win = float(np.mean(wins)) if wins else 0.0
        avg_loss = float(np.mean(losses)) if losses else 0.0
        plr = avg_win / abs(avg_loss) if losses else float("inf")
        rows.append({
            "打法": name, "交易": n, "交易胜率": win_rate,
            "平均盈": avg_win, "平均亏": avg_loss, "盈亏比": plr,
            "总收益42均": float(np.mean(rets_avg)),
            "胜42只": int(np.sum(np.array(rets_avg) > 0)),
            "均持仓天": float(np.mean([t for t, _ in all_segs])),
        })
    out = pd.DataFrame(rows)
    disp = out.copy()
    disp["交易胜率"] = disp["交易胜率"].map(lambda x: f"{x:.1%}")
    disp["平均盈"] = disp["平均盈"].map(lambda x: f"{x:+.2%}")
    disp["平均亏"] = disp["平均亏"].map(lambda x: f"{x:+.2%}")
    disp["盈亏比"] = disp["盈亏比"].map(lambda x: f"{x:.2f}")
    disp["总收益42均"] = disp["总收益42均"].map(lambda x: f"{x:+.2%}")
    print("=" * 120)
    print("交易级胜率 / 盈亏比（42只×3年，收盘口径，次日生效，无费用）")
    print("=" * 120)
    print("按盈亏比排序：")
    print(disp.sort_values("盈亏比", ascending=False).to_string(index=False))
    print("\n按交易胜率排序：")
    print(disp.sort_values("交易胜率", ascending=False).to_string(index=False))
    out.to_csv(HERE / "大池子_交易胜率盈亏比.txt", index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
