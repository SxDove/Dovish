# -*- coding: utf-8 -*-
"""
E 族轮动测试 — 全池择强轮动（全池×3年，统一口径：t日收盘信号 → t+1日持有）。

E1  斜率强度轮动：每天持有 A10>0° 中最强者（1只全仓），无强者空仓
E1c 加 A20>0 过滤（中期确认）/ E1a 前3强等权
E2  双强持强：每天 A10 前2名中持更强者（vs 等权持 top2 对照）
E2p 固定配对持强：医药/中药、纳指/恒科、黄金/豆粕、证券/银行、酒/家电
M 系列（gugu3 五福动量）：score = 年化收益(加权斜率×250) × 加权R²，
   对数价格 20日+当日 指数加权回归（半衰期10天），同 咕咕嘎嘎2.2 calculate_momentum_score
M1  五福动量单强（score>0 取最高，无过滤）
M1f 五福动量单强+完整过滤（R²≥0.6 / 20日≤100 / 5日≤100 / 3日≥0）
M3  斜率+动量双因子：A10>0 池中取五福动量最高
M4  五福动量前3等权 / M4f 过滤版前3等权
M5  A10>0 中五福动量前3等权
换手率 = 持仓变化次数 / 总天数（年化 ×242）

用法：unset http_proxy https_proxy all_proxy && cd 斜率研究 && PYTHONIOENCODING=utf-8 ../../backend/.venv/Scripts/python e_rotation.py
"""

from pathlib import Path
import pandas as pd
import numpy as np

from analyze_strategies import load_all

HERE = Path(__file__).resolve().parent


def build_panel():
    dfs = load_all()
    all_dates = set()
    for d in dfs.values():
        all_dates.update(d["date"].dt.strftime("%Y-%m-%d"))
    dates = sorted(all_dates)
    p = pd.DataFrame(index=dates)
    for c, d in dfs.items():
        d2 = d.copy()
        d2["date_s"] = d2["date"].dt.strftime("%Y-%m-%d")
        d2 = d2.set_index("date_s")
        p[f"{c}_a10"] = d2["a10"]
        p[f"{c}_a20"] = d2["a20"]
        p[f"{c}_a5"] = d2["a5"]
        p[f"{c}_a5_d"] = d2["a5"].diff()
        p[f"{c}_close"] = d2["close"]
        p[f"{c}_open"] = d2["open"]
        p[f"{c}_ret"] = d2["ret"]
        # gugu3 五福动量: 对数价格 21点 指数加权回归（半衰期10天）
        for lb in (20, 5, 3):
            p[f"{c}_mom{lb}"], p[f"{c}_r2{lb}"], p[f"{c}_ann{lb}"] = momentum_series(d2["close"], lb)
    return p, dfs


def _wls(prices, lb, halflife=10):
    """21点窗口加权回归 → (score=年化×R², ann, r2)。prices 末尾21点含当日。"""
    y = np.log(np.asarray(prices, dtype=float))
    n = len(y)
    x = np.arange(n)
    w = np.exp(-np.arange(n)[::-1] / halflife)
    W = w ** 2
    Ws = W.sum()
    xb = (W * x).sum() / Ws
    yb = (W * y).sum() / Ws
    dx = x - xb
    dy = y - yb
    vx = (W * dx ** 2).sum()
    if vx == 0:
        return 0.0, 0.0, 0.0
    slope = (W * dx * dy).sum() / vx
    intercept = yb - slope * xb
    ann = np.exp(slope * 250) - 1
    pred = slope * x + intercept
    ss_res = (W * (y - pred) ** 2).sum()
    ss_tot = (W * (y - y.mean()) ** 2).sum()
    r2 = 1 - ss_res / ss_tot if ss_tot else 0.0
    return ann * r2, ann, r2


def momentum_series(close, lb, halflife=10):
    """整段序列的动量 score / 年化 / R²（rolling，半衰期10天）"""
    px = close.values
    n = len(px)
    out_s = np.full(n, np.nan)
    out_a = np.full(n, np.nan)
    out_r = np.full(n, np.nan)
    for i in range(lb, n):
        s, a, r = _wls(px[i - lb:i + 1], lb, halflife)
        out_s[i], out_a[i], out_r[i] = s, a, r
    return pd.Series(out_s, index=close.index), pd.Series(out_a, index=close.index), pd.Series(out_r, index=close.index)


def run_rotation(p, selector, name):
    """selector: 每日返回持仓代码列表（当日信号）→ 次日生效。returns (收益, 换手次数)"""
    n = len(p)
    port = np.zeros(n)
    turns = 0
    prev = None
    for i in range(1, n):  # i 日收益由 i-1 日信号决定
        picks = tuple(selector(p.iloc[i - 1])) if i > 0 else ()
        if picks:
            vals = [p.iloc[i][f"{c}_ret"] for c in picks
                    if not np.isnan(p.iloc[i][f"{c}_ret"])]
            port[i] = float(np.mean(vals)) if vals else 0.0
        if picks != prev:
            turns += 1
            prev = picks
    total = float((1 + port).prod()) - 1
    return total, turns


def main():
    p, dfs = build_panel()
    codes = [c for c in p.columns if c.endswith("_a10")]
    codes = sorted(set(c[:-4] for c in codes))
    bh = {c: float((1 + p[f"{c}_ret"].fillna(0)).prod()) - 1 for c in codes}
    base = float((1 + pd.DataFrame({c: p[f"{c}_ret"] for c in codes}).mean(axis=1)).prod()) - 1

    print("=" * 100)
    print(f"E 族轮动测试（{len(codes)}只×3年，t日信号→t+1持有，无费用；基准：全池等权持有 {base*100:.2f}%）")
    print("=" * 100)

    def a10(c):
        return p[f"{c}_a10"].iloc[i]

    tests = {}

    # E1 单强
    def sel1(row, min_a10=0.0, need_a20=False):
        best = None
        for c in codes:
            a = row[f"{c}_a10"]
            if np.isnan(a) or a <= min_a10:
                continue
            if need_a20 and not (row[f"{c}_a20"] > 0):
                continue
            if best is None or a > row[f"{best}_a10"]:
                best = c
        return [best] if best else []

    tests["E1 单强 A10>0"] = lambda row: sel1(row)
    tests["E1c 单强 A10>0+A20>0"] = lambda row: sel1(row, need_a20=True)

    # E1a 前3强等权
    def sel_topk(row, k=3, need_a20=False):
        cand = [c for c in codes if not np.isnan(row[f"{c}_a10"]) and row[f"{c}_a10"] > 0
                and (not need_a20 or row[f"{c}_a20"] > 0)]
        cand.sort(key=lambda c: row[f"{c}_a10"], reverse=True)
        return cand[:k]

    tests["E1a 前3强等权"] = lambda row: sel_topk(row, 3)
    tests["E1c3 前3强等权+A20>0"] = lambda row: sel_topk(row, 3, need_a20=True)

    # E2 双强持强（top2 中更强）
    def sel_top2_strong(row):
        cand = sel_topk(row, 2)
        if len(cand) < 2:
            return cand
        return [max(cand, key=lambda c: row[f"{c}_a10"])]

    tests["E2 双强持强"] = sel_top2_strong
    tests["E2b 双强等权"] = lambda row: sel_topk(row, 2)

    # ═══════ M 系列：gugu3 五福动量轮动 ═══════
    def mom_scores(row, lb=20):
        return {c: row[f"{c}_mom{lb}"] for c in codes}

    def sel_mom(row, need_filter=False, need_a10=False, k=1):
        cand = []
        for c in codes:
            s = row[f"{c}_mom20"]
            if np.isnan(s) or s <= 0:
                continue
            if need_a10 and not (row[f"{c}_a10"] > 0):
                continue
            if need_filter:
                if np.isnan(row[f"{c}_r220"]) or row[f"{c}_r220"] < 0.6:
                    continue
                if not (np.isnan(row[f"{c}_mom5"]) or row[f"{c}_mom5"] <= 100):
                    continue
                if not (np.isnan(row[f"{c}_mom3"]) or row[f"{c}_mom3"] >= 0):
                    continue
            cand.append((c, s))
        cand.sort(key=lambda x: x[1], reverse=True)
        return [c for c, _ in cand[:k]]

    tests["M1 五福动量单强"] = lambda row: sel_mom(row)
    tests["M1f 动量单强+全过滤"] = lambda row: sel_mom(row, need_filter=True)
    tests["M3 斜率+动量双因子"] = lambda row: sel_mom(row, need_a10=True)
    tests["M4 五福动量前3等权"] = lambda row: sel_mom(row, k=3)
    tests["M4f 动量前3+全过滤"] = lambda row: sel_mom(row, need_filter=True, k=3)
    tests["M5 A10>0中动量前3"] = lambda row: sel_mom(row, need_a10=True, k=3)

    print(f"\n{'策略':<24}{'收益':>9}{'超额':>8}{'换手次':>7}{'年化换手':>9}")
    for name, f in tests.items():
        r, turns = run_rotation(p, f, name)
        print(f"{name:<24}{r*100:>+8.2f}%{r*100-base*100:>+8.2f}pt{turns:>7}{turns/3:>8.0f}次/年")

    # E2p 固定配对持强
    PAIRS = [("512010", "159647"), ("513100", "513180"), ("518880", "159985"),
             ("512880", "512800"), ("512690", "159730")]
    PAIR_NAMES = [("医药", "中药"), ("纳指", "恒科"), ("黄金", "豆粕"), ("证券", "银行"), ("酒", "家电")]
    print(f"\nE2p 固定配对持强（A10 强者持有，vs 等权持有配对）:")
    for (a, b), (na, nb) in zip(PAIRS, PAIR_NAMES):
        def sel_pair(row, x=a, y=b):
            ax, ay = row[f"{x}_a10"], row[f"{y}_a10"]
            if np.isnan(ax) and np.isnan(ay):
                return []
            if np.isnan(ay) or (not np.isnan(ax) and ax > ay):
                return [x] if not np.isnan(ax) else [y]
            return [y]
        r_s, t_s = run_rotation(p, sel_pair, f"{na}/{nb}持强")
        r_e, _ = run_rotation(p, lambda row, x=a, y=b: [x, y], f"{na}/{nb}等权")
        print(f"  {na}/{nb}: 持强 {r_s*100:+7.2f}%（换手{t_s}） vs 等权 {r_e*100:+7.2f}%")

    # E1 明细：每年表现 + 持票分布 + 费用敏感度
    n = len(p)
    years = ["2023-08-21~2024-08-20", "2024-08-21~2025-08-20", "2025-08-21~2026-08-19"]
    # 每日持仓记录（E1）
    hold = [None] * n
    for i in range(1, n):
        picks = sel1(p.iloc[i - 1])
        hold[i] = picks[0] if picks else None
    r1, t1 = run_rotation(p, sel1, "E1")
    held_days = sum(1 for h in hold if h)
    print(f"\nE1 单强：换手 {t1} 次（{t1/3:.0f}次/年），持仓 {held_days} 天（{held_days/(n-1)*100:.0f}%），其余空仓")
    for y in years:
        s, e = y.split("~")
        seg = [i for i in range(n) if s <= p.index[i] <= e]
        rets = []
        for i in seg:
            if hold[i]:
                rv = p.iloc[i][f"{hold[i]}_ret"]
                if not np.isnan(rv):
                    rets.append(rv)
        if rets:
            r = float(np.prod(1 + np.array(rets, dtype=float))) - 1
            n_hold = len(rets)
            print(f"  {y}: 收益 {r*100:+7.2f}%  持有 {n_hold}/{len(seg)} 天")
    # 持票分布（换手是否集中于少数票）
    from collections import Counter
    cnt = Counter(h for h in hold if h)
    top3 = cnt.most_common(3)
    print(f"  持票分布 top3: {', '.join(f'{c} {k}天' for c, k in top3)}（共{len(cnt)}只被持有）")
    # 费用敏感度：每次换手 cost%（单边，买卖各算）
    for cost in (0.05, 0.1, 0.2):
        r_cost = r1 - (t1 * cost / 100)
        print(f"  费用敏感性 换手成本{cost}%/次双边: 收益 {r_cost*100:+.2f}%（扣{t1*cost/100*100:.1f}pt）")
    # 与最强单票对比
    best_single = max(bh, key=bh.get)
    worst_single = min(bh, key=bh.get)
    print(f"对照：全池里最强单票 {best_single} +{bh[best_single]*100:.1f}%  最差 {worst_single} {bh[worst_single]*100:+.1f}%")

    # ═══════ R² 过滤扫描 + M1f 全过滤拆解 ═══════
    print("\n" + "=" * 100)
    print("R² 过滤检测（基底 M1 五福动量单强 score>0）")
    print("=" * 100)
    def sel_r2(row, r2_min=0.0, k=1, extra=()):
        cand = []
        for c in codes:
            s = row[f"{c}_mom20"]
            if np.isnan(s) or s <= 0:
                continue
            r2 = row[f"{c}_r220"]
            if np.isnan(r2) or r2 < r2_min:
                continue
            ok = True
            for cond in extra:  # ('mom20', 100) / ('mom5', 100) / ('mom3', 0)
                v = row[f"{c}_{cond[0]}"]
                if not (np.isnan(v) or v <= cond[1]):
                    ok = False
                    break
            if not ok:
                continue
            cand.append((c, s))
        cand.sort(key=lambda x: x[1], reverse=True)
        return [c for c, _ in cand[:k]]

    print(f"\n{'R²阈值':>8}{'收益':>9}{'超额':>8}{'换手':>6}{'年化换手':>8}")
    for thr in (0.0, 0.2, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
        r, t = run_rotation(p, lambda row, t=thr: sel_r2(row, t), f"R2>{thr}")
        print(f"R²≥{thr:<5.1f}{r*100:>+8.2f}%{r*100-base*100:>+8.2f}pt{t:>6}{t/3:>8.0f}次/年")

    # M1f 全过滤 = R²≥0.6 + 20日≤100 + 5日≤100 + 3日≥0；逐个加回去定位主因
    print(f"\nM1f 全过滤拆解（M1 → 逐项加过滤）：")
    combos = [
        ("R²≥0.6 单独", 0.6, ()),
        ("+20日动量≤100", 0.6, (("mom20", 100),)),
        ("+5日动量≤100", 0.6, (("mom20", 100), ("mom5", 100))),
        ("+3日动量≥0（=M1f全过滤）", 0.6, (("mom20", 100), ("mom5", 100), ("mom3", 0))),
        ("仅20日≤100", 0.0, (("mom20", 100),)),
        ("仅5日≤100", 0.0, (("mom5", 100),)),
        ("仅3日≥0", 0.0, (("mom3", 0),)),
    ]
    for name, thr, ex in combos:
        r, t = run_rotation(p, lambda row, t=thr, e=ex: sel_r2(row, t, extra=e), name)
        print(f"  {name:<24}{r*100:>+8.2f}% ({r*100-base*100:+7.2f}pt)  换手{t}")

    # 前3等权下 R² 过滤（分散底座）
    print(f"\n前3等权下的 R² 过滤：")
    for thr in (0.0, 0.4, 0.6, 0.8):
        r, t = run_rotation(p, lambda row, t=thr: sel_r2(row, t, k=3), f"top3 R2>{thr}")
        print(f"  R²≥{thr:.1f} top3等权: {r*100:+8.2f}%（{r*100-base*100:+7.2f}pt） 换手{t}")

    # ═══════ E1c 底座（A10 单强+A20>0）× R² 过滤 ═══════
    print(f"\nE1c 底座（A10 最强且 A20>0）× R² 过滤：")
    def sel_e1c_r2(row, r2_min=0.0, k=1):
        cand = []
        for c in codes:
            a10 = row[f"{c}_a10"]
            if np.isnan(a10) or a10 <= 0:
                continue
            if not (row[f"{c}_a20"] > 0):
                continue
            r2 = row[f"{c}_r220"]
            if np.isnan(r2) or r2 < r2_min:
                continue
            cand.append((c, a10))
        cand.sort(key=lambda x: x[1], reverse=True)
        return [c for c, _ in cand[:k]]

    for thr in (0.0, 0.2, 0.4, 0.6, 0.8, 0.9):
        r, t = run_rotation(p, lambda row, t=thr: sel_e1c_r2(row, t), f"E1c R2>{thr}")
        print(f"  E1c+R²≥{thr:<4.1f}  {r*100:+8.2f}%（{r*100-base*100:+7.2f}pt） 换手{t}")
    for thr in (0.0, 0.6, 0.8):
        r, t = run_rotation(p, lambda row, t=thr: sel_e1c_r2(row, t, k=3), f"E1c3 R2>{thr}")
        print(f"  E1c3(top3)+R²≥{thr:<4.1f}  {r*100:+8.2f}%（{r*100-base*100:+7.2f}pt） 换手{t}")

    def sel_ka20(row, k):
        """A10>0 且 A20>0 中按 A10 取前 K 只（K 扫描用，无 R² 门槛）"""
        cand = [c for c in codes if not np.isnan(row[f"{c}_a10"]) and row[f"{c}_a10"] > 0
                and row[f"{c}_a20"] > 0]
        cand.sort(key=lambda c: row[f"{c}_a10"], reverse=True)
        return cand[:k]

    # 反向验证：R²<0.6 被过滤期间，选强照做会怎样（=被过滤掉的收益段）
    n = len(p)
    excl_rets, excl_kept = [], 0
    for i in range(1, n):
        row = p.iloc[i - 1]
        picks = sel_r2(row, 0.6)
        if not picks:  # R²<0.6 被过滤日
            alt = sel_r2(row, -1.0)
            if alt:
                rv = p.iloc[i][f"{alt[0]}_ret"]
                if not np.isnan(rv):
                    excl_rets.append(rv)
                excl_kept += 1
    r_excl = float(np.prod(1 + np.array(excl_rets, dtype=float))) - 1 if excl_rets else 0.0
    print(f"\n反向验证：R²<0.6 被过滤的天数里照旧选强 → {r_excl*100:+.2f}%（{excl_kept}天，若可交易）")
    print("（>0 说明过滤砍掉赚钱段；<0 说明过滤躲开亏钱段）")

    # ═══════ 轮动↔锁仓 组合测试 ═══════
    print("\n" + "=" * 100)
    print("轮动↔锁仓 组合：K扫描 / 风控叠加 / 资金分层")
    print("=" * 100)

    def max_dd(port):
        nav = np.cumprod(1 + port)
        return float(((nav / np.maximum.accumulate(nav)) - 1).min())

    def run_full(p, selector):
        """返回 (port 日收益序列, 换手次数)"""
        port = np.zeros(len(p))
        turns = 0
        prev = None
        for i in range(1, len(p)):
            picks = tuple(selector(p.iloc[i - 1])) if i > 0 else ()
            if picks:
                vals = [p.iloc[i][f"{c}_ret"] for c in picks
                        if not np.isnan(p.iloc[i][f"{c}_ret"])]
                port[i] = float(np.mean(vals)) if vals else 0.0
            if picks != prev:
                turns += 1
                prev = picks
        return port, turns

    # K 扫描：A10>0 且 A20>0 中取前 K 只等权（K=1→极端轮动，K=42→全趋势票≈锁仓T1）
    print(f"\nK 扫描（A10>0&A20>0 中取前 K 只等权，K=1 即 E1c，K=42≈锁仓T1）：")
    print(f"{'K':>4}{'收益':>10}{'超额':>8}{'换手':>7}{'年化换手':>9}{'最大回撤':>9}")
    for k in (1, 2, 3, 5, 8, 12, 20, 30, 42):
        port, t = run_full(p, lambda row, k=k: sel_ka20(row, k))
        r = float((1 + port).prod()) - 1
        dd = max_dd(port)
        print(f"K={k:<3}{r*100:>+9.2f}%{r*100-base*100:>+8.2f}pt{t:>7}{t/3:>8.0f}次/年{dd*100:>+8.1f}%")

    # E1c+R²≥0.4 单强 加 D2 暴跌回避 / ATR 止损（简化：持仓期 trail 止损）
    def run_e1c_variants(p, r2_min=0.4, use_d2=False, use_atr=False, k_atr=1.5, trail=0.06):
        n = len(p)
        port = np.zeros(n)
        skip = 0
        turns = 0
        prev = None
        for i in range(1, n):
            if skip > 0:
                skip -= 1
                if prev is not None:
                    turns += 1
                    prev = None
                continue
            row = p.iloc[i - 1]
            picks = tuple(sel_e1c_r2(row, r2_min, k=1)) if i > 0 else ()
            if picks:
                c = picks[0]
                rv = p.iloc[i][f"{c}_ret"]
                if not np.isnan(rv):
                    port[i] = rv
                # i 日收盘检查持有票触发离场 → i+1 空仓（skip=1）
                if i + 1 < n:
                    row1 = p.iloc[i]
                    trig = False
                    if use_d2 and not np.isnan(row1[f"{c}_a5_d"]) and row1[f"{c}_a5_d"] < -20:
                        trig = True
                    if use_atr and not np.isnan(row1[f"{c}_close"]):
                        buy_ref = p.iloc[i - 1][f"{c}_close"]  # 信号日收盘=买入价
                        if not np.isnan(buy_ref) and row1[f"{c}_close"] <= buy_ref * (1 - trail):
                            trig = True
                    if trig:
                        skip = 1
            if picks != prev:
                turns += 1
                prev = picks
        return port, turns

    print(f"\nE1c+R²≥0.4 单强 加风控（触发次日空仓，后日恢复选强）：")
    for name, d2, atr in (("无风控", False, False), ("+D2暴跌回避", True, False),
                          ("+trail止损6%", False, True), ("+D2+trail", True, True)):
        port, t = run_e1c_variants(p, use_d2=d2, use_atr=atr)
        r = float((1 + port).prod()) - 1
        dd = max_dd(port)
        print(f"  {name:<16}{r*100:>+9.2f}%（{r*100-base*100:+7.2f}pt）  DD {dd*100:+.1f}%  换手{t}（{t/3:.0f}次/年）")
        for cost in (0.1, 0.2):
            print(f"    费用{cost}%/次双边: {r*100 - t*cost:+.2f}%（扣{t*cost:.1f}pt）")

    # 资金分层：α×轮动(E1c+R²0.4) + (1−α)×全池等权持有
    bh_port = np.zeros(len(p))
    for i in range(1, len(p)):
        vals = [p.iloc[i][f"{c}_ret"] for c in codes if not np.isnan(p.iloc[i][f"{c}_ret"])]
        bh_port[i] = float(np.mean(vals)) if vals else 0.0
    rot_port, _ = run_e1c_variants(p, use_d2=False, use_atr=False)
    print(f"\n资金分层 α×轮动(E1c+R²0.4) + (1−α)×全池等权持有：")
    print(f"{'α':>5}{'收益':>10}{'超额':>8}{'最大回撤':>9}")
    for alpha in (0.0, 0.2, 0.4, 0.5, 0.6, 0.8, 1.0):
        port = alpha * rot_port + (1 - alpha) * bh_port
        r = float((1 + port).prod()) - 1
        dd = max_dd(port)
        print(f"α={alpha:<3.1f}{r*100:>+9.2f}%{r*100-base*100:>+8.2f}pt{dd*100:>+8.1f}%")


if __name__ == "__main__":
    main()
