# -*- coding: utf-8 -*-
"""
池 × 状态 × 打法 三维交叉（2026-08-20 修复数据后重查）：
  每个属性池（v2 多标签）在牛/熊/震下，轮动是否总是最强？其他因子有无池内活口？
  打法：轮动1/top3、T1锁仓、T3加仓、B3金叉、H1超跌、V2粘合、G2超卖（BIAS10）
  状态：510300 A20 实时分档（>5°牛 / <-5°熊 / 其余震荡），段内按日 mask 聚合
用法：unset http_proxy https_proxy all_proxy && cd 斜率研究 && PYTHONIOENCODING=utf-8 ../../backend/.venv/Scripts/python cross_strategies.py
"""
import numpy as np
import pandas as pd

from e_rotation import build_panel
from market_timing_pool import ATTR_POOL, load_market, max_dd

p, dfs = build_panel()
codes = sorted(set(c[:-4] for c in p.columns if c.endswith("_a10")))
market = load_market()

# BIAS10 预计算
for c in codes:
    cl = p[f"{c}_close"]
    p[f"{c}_bias10"] = cl / cl.rolling(10).mean() - 1
# V2 需要的 5 日 spread（A5 波动区间）
for c in codes:
    p[f"{c}_spread5"] = p[f"{c}_a5"].rolling(5).max() - p[f"{c}_a5"].rolling(5).min()

# 状态序列（实时分档，不确认）
def state_of(ds):
    if ds not in market.index:
        return "?"
    a20 = market.loc[ds, "a20"]
    if np.isnan(a20):
        return "?"
    return "牛" if a20 > 5 else ("熊" if a20 < -5 else "震荡")
cs = pd.Series([state_of(d) for d in p.index], index=p.index)

POOLS = {"全池": codes}
for k in ATTR_POOL:
    POOLS[k] = [c for c in ATTR_POOL[k] if c in codes]


def run_strat(pool, fn):
    """fn(i, row0, row_m1, holding) -> (picks, weights, holding)；t-1信号 → t收益"""
    n = len(p)
    port = np.zeros(n)
    days = 0
    holding = []
    for i in range(1, n):
        row0 = p.iloc[i - 1]
        row_m1 = p.iloc[i - 2] if i >= 2 else row0
        picks, w, holding = fn(i, row0, row_m1, holding, pool)
        vals = [(p.iloc[i][f"{c}_ret"], w[j]) for j, c in enumerate(picks)
                if not np.isnan(p.iloc[i][f"{c}_ret"])]
        if vals:
            ws = np.array([v for _, v in vals])
            if ws.sum() > 0:
                port[i] = float(np.average([v for v, _ in vals], weights=ws))
            else:
                port[i] = 0.0
        if picks:
            days += 1
    return port, days


def cand_pos(row0, pool):
    return [c for c in pool if not np.isnan(row0[f"{c}_a10"]) and row0[f"{c}_a10"] > 0
            and not np.isnan(row0[f"{c}_a20"]) and row0[f"{c}_a20"] > 0]


def mk_rot(k):
    def fn(i, row0, row_m1, holding, pool):
        cand = cand_pos(row0, pool)
        cand.sort(key=lambda c: row0[f"{c}_a10"], reverse=True)
        return cand[:k], [1.0] * min(k, len(cand)), holding
    return fn


def mk_t1():
    def fn(i, row0, row_m1, holding, pool):
        picks = cand_pos(row0, pool)
        return picks, [1.0] * len(picks), holding
    return fn


def mk_t3():
    def fn(i, row0, row_m1, holding, pool):
        picks = cand_pos(row0, pool)
        w = []
        out = []
        for c in picks:
            up3 = row0[f"{c}_a5_d"] > 0 and row_m1[f"{c}_a5_d"] > 0 \
                and p.iloc[i - 3][f"{c}_a5_d"] > 0 if i >= 3 else False
            out.append(c)
            w.append(1.5 if up3 else 1.0)
        return out, w, holding
    return fn


def mk_b3():
    def fn(i, row0, row_m1, holding, pool):
        out, nh = [], []
        for c in pool:
            if c in holding:
                if row0[f"{c}_a10"] <= 0 or row0[f"{c}_a20"] <= 0:
                    continue
                out.append(c); nh.append(c)
            else:
                if np.isnan(row0[f"{c}_a5"]) or np.isnan(row_m1[f"{c}_a5"]) or np.isnan(row0[f"{c}_a10"]):
                    continue
                gold = row0[f"{c}_a5"] > row0[f"{c}_a10"] and row_m1[f"{c}_a5"] <= row_m1[f"{c}_a10"]
                if gold and row0[f"{c}_a20"] > 0:
                    out.append(c); nh.append(c)
        return out, [1.0] * len(out), nh
    return fn


def mk_h1():
    def fn(i, row0, row_m1, holding, pool):
        out, nh = [], []
        for c in pool:
            if c in holding:
                if row0[f"{c}_a5"] > 0:
                    continue
                out.append(c); nh.append(c)
            else:
                if not np.isnan(row0[f"{c}_a5"]) and not np.isnan(row0[f"{c}_a20"]) \
                        and row0[f"{c}_a5"] < -45 and row0[f"{c}_a20"] > 0:
                    out.append(c); nh.append(c)
        return out, [1.0] * len(out), nh
    return fn


def mk_v2():
    def fn(i, row0, row_m1, holding, pool):
        out, nh = [], []
        for c in pool:
            if c in holding:
                death = row0[f"{c}_a5"] < row0[f"{c}_a10"] and row_m1[f"{c}_a5"] >= row_m1[f"{c}_a10"]
                if death or row0[f"{c}_a10"] <= 0:
                    continue
                out.append(c); nh.append(c)
            else:
                if np.isnan(row0[f"{c}_spread5"]) or np.isnan(row0[f"{c}_a5"]) \
                        or np.isnan(row_m1[f"{c}_a5"]) or np.isnan(row0[f"{c}_a10"]):
                    continue
                flat = row0[f"{c}_spread5"] < 10
                gold = row0[f"{c}_a5"] > row0[f"{c}_a10"] and row_m1[f"{c}_a5"] <= row_m1[f"{c}_a10"]
                if flat and gold and row0[f"{c}_a20"] > 0:
                    out.append(c); nh.append(c)
        return out, [1.0] * len(out), nh
    return fn


def mk_g2():
    """BIAS10<-5% 买入；BIAS10>-2% 或持有≥10天卖出"""
    hold_days = {}

    def fn(i, row0, row_m1, holding, pool):
        out, nh = [], []
        for c in pool:
            if c in holding:
                hold_days[c] = hold_days.get(c, 0) + 1
                if row0[f"{c}_bias10"] > -0.02 or hold_days[c] >= 10:
                    del hold_days[c]
                    continue
                out.append(c); nh.append(c)
            else:
                if not np.isnan(row0[f"{c}_bias10"]) and row0[f"{c}_bias10"] < -0.05:
                    hold_days[c] = 0
                    out.append(c); nh.append(c)
        return out, [1.0] * len(out), nh
    return fn


STRATS = {
    "轮动1": mk_rot(1), "轮动3": mk_rot(3),
    "T1锁仓": mk_t1(), "T3加仓": mk_t3(),
    "B3金叉": mk_b3(), "H1超跌": mk_h1(),
    "V2粘合": mk_v2(), "G2超卖": mk_g2(),
}

print("=" * 150)
print("池 × 状态 × 打法 三维交叉（修复后 43只×3年；每格=段内累计）")
print("=" * 150)

# 收集结果
results = {}
totals = {}
for pool_name, pool in POOLS.items():
    if not pool:
        continue
    for sname, fn in STRATS.items():
        port, days = run_strat(pool, fn)
        total = float((1 + port).prod()) - 1
        dd = max_dd(port)
        segs = {}
        for st in ("牛", "熊", "震荡"):
            m = (cs == st).values
            segs[st] = float((1 + np.where(m, port, 0)).prod()) - 1
        results[(pool_name, sname)] = segs
        totals[(pool_name, sname)] = (total, dd)

STATES = ("牛", "熊", "震荡")
POOL_ORDER = ["全池", "成长", "事件", "海外", "慢牛", "防御", "周期", "商品", "金融"]

# 3 张二维矩阵表（池 × 打法，段内收益 %）
for st in STATES:
    print(f"\n## {st}段  池子 × 打法  收益矩阵（%）")
    header = f"{'池\\打法':<8}" + "".join(f"{s:>10}" for s in STRATS)
    print(header)
    print("-" * len(header))
    for pn in POOL_ORDER:
        if pn not in POOLS:
            continue
        vals = [results[(pn, s)][st] * 100 for s in STRATS]
        best_i = int(np.argmax(vals))
        row = f"{pn:<8}"
        for j, s in enumerate(STRATS):
            mark = "*" if j == best_i else " "
            row += f"{vals[j]:>+9.1f}{mark}"
        print(row)

# 3 年合计 + 回撤参考表
print(f"\n## 3年合计（%）× 回撤（%）—— 括号内为回撤")
header = f"{'池\\打法':<8}" + "".join(f"{s:>17}" for s in STRATS)
print(header)
print("-" * len(header))
for pn in POOL_ORDER:
    if pn not in POOLS:
        continue
    row = f"{pn:<8}"
    for s in STRATS:
        t, dd = totals[(pn, s)]
        row += f"{t*100:>+9.1f}/({dd*100:>+5.1f})"
    print(row)
