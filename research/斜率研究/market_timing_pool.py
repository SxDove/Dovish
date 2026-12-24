# -*- coding: utf-8 -*-
"""
大盘择时 + 池子选择（2026-08）
- 大盘信号：510300（沪深300 ETF）A10/A20/A5 斜率角度（宽基/510300_三年斜率.csv）
- 闸门规则：大盘斜率 > 阈值 才允许持仓（信号日收盘判定 → 次日生效，与全体系口径一致）
- 池子选择：5 性格组（成长波动18/消费慢牛9/周期脉冲9/防守稳健2/商品避险4）
  · 组间轮动：每天选"组 A10 均值"最强组，组内单强/组内等权
  · 状态×池子：510300 A20 分档（>+5°牛 / <-5°熊 / 其余震荡，同 market_segments.py），
    牛段选成长、熊段空仓/商品、震荡段防守+商品，对比恒持
- 组合：闸门 × 全池轮动 / 组间轮动
基线对照：42只等权 +33.22%；E1c+R²≥0.4+D2+trail 全池单强 +949.98%（e_rotation.py）

用法：unset http_proxy https_proxy all_proxy && cd 斜率研究 && PYTHONIOENCODING=utf-8 ../../backend/.venv/Scripts/python market_timing_pool.py
"""

from pathlib import Path
import numpy as np
import pandas as pd

from e_rotation import build_panel

HERE = Path(__file__).resolve().parent

# ═══ 多标签属性体系 v2（2026-08 定稿：行为属性池） ═══
# 每票 1~3 个行为属性：成长=高波动进攻 / 慢牛=低波缓涨 / 事件=脉冲 / 周期=经济周期 / 商品=避险 / 防御=跌市抗跌
CODE_LABELS = {
    # 成长（15）：科技8 + 新能源4 + 军工 + 机床 + 创新药
    "562500": ["成长"], "516920": ["成长"], "515050": ["成长"], "159997": ["成长"],
    "159852": ["成长"], "159819": ["成长"], "512980": ["成长"], "159786": ["成长"],
    "515790": ["成长"], "159755": ["成长"], "516160": ["成长"], "512580": ["成长"],
    "512660": ["成长", "事件"],  # 军工：地缘/军贸事件
    "159667": ["成长"],
    "159992": ["成长", "防御"],  # 创新药：医药防御
    # 事件（2）：军工（上）+ 农业
    "159825": ["事件", "周期"],  # 农业：猪瘟/收储/天气事件 + 猪周期
    # 海外（4）：纳指/标普/日经/恒科（非成长）
    "513100": ["海外"], "513500": ["海外"], "513000": ["海外"], "513180": ["海外"],
    # 慢牛（7）：低波缓涨（酒/家电/中药/器械/医药/红利2）
    "512690": ["慢牛"], "159730": ["慢牛"], "159647": ["慢牛"], "159883": ["慢牛"],
    "512010": ["慢牛", "防御"],  # 医药：慢牛+防御
    "512890": ["慢牛"], "515080": ["慢牛"],  # 红利低波/中证红利：最典型低波
    # 防御（5）：物流/电力/银行/医药/创新药
    "516010": ["防御"], "159611": ["防御"],
    "512800": ["周期", "金融", "防御"],  # 银行：高股息防御
    # 周期（11）：有色股票/稀土/煤炭/钢铁/油气（国内周期股）+ 房地产/证券/非银
    "512400": ["周期"],  # 有色股票：国内股票，跟股市走（与沪深300相关0.69），不是避险商品
    "516780": ["周期", "商品"], "515220": ["周期", "商品"],
    "515210": ["周期", "商品"], "159697": ["周期", "商品"],
    "512200": ["周期"], "512880": ["周期", "金融"], "512070": ["周期", "金融"],
    # 商品（9）：真商品价格（周期商品4 + 纯商品4 + 有色期货）
    "518880": ["商品"], "161226": ["商品"], "501018": ["商品"], "159985": ["商品"],
    "159980": ["商品"],  # 有色期货：上期所真商品价格（与沪深300相关0.44），避险属性
}

ATTR_POOL = {}
for _c, _ls in CODE_LABELS.items():
    for _a in _ls:
        ATTR_POOL.setdefault(_a, []).append(_c)


def load_market():
    d = pd.read_csv(HERE / "宽基" / "510300_三年斜率.csv", encoding="utf-8-sig")
    d["date_s"] = pd.to_datetime(d["date"].astype(str), format="%Y%m%d").dt.strftime("%Y-%m-%d")
    for c in ("a5", "a10", "a20"):
        d[f"{c}_d"] = d[c].diff()
    return d.set_index("date_s")


def max_dd(port):
    nav = np.cumprod(1 + port)
    return float(((nav / np.maximum.accumulate(nav)) - 1).min())


def sel_attr(codes, row, attrs, k=3):
    """按行为属性池选（多标签）：attrs 并集 ∩ A10>0&A20>0，A10 降序 top-k"""
    pool = set()
    for a in attrs:
        pool.update(ATTR_POOL.get(a, []))
    cand = [c for c in codes if c in pool and not np.isnan(row[f"{c}_a10"])
            and not np.isnan(row[f"{c}_a20"]) and row[f"{c}_a10"] > 0 and row[f"{c}_a20"] > 0]
    cand.sort(key=lambda c: row[f"{c}_a10"], reverse=True)
    return cand[:k]


def run_rot(p, codes, selector, gate=None, market=None, gate_col="a20", gate_thr=0.0,
            skip_days_after_crash=False, trail=0.06, use_d2=True):
    """轮动循环：t日信号 → t+1 持有；gate(t日大盘) 为 False → t+1 空仓。
    skip_days_after_crash: D2/trail 次日回避（同 e_rotation.run_e1c_variants）"""
    n = len(p)
    port = np.zeros(n)
    skip = 0
    turns = 0
    prev = None
    held_days = 0
    for i in range(1, n):
        if skip > 0:
            skip -= 1
            if prev is not None:
                turns += 1
                prev = None
            continue
        ds = p.index[i]
        if gate is not None:
            gv = market.loc[ds, gate_col] if ds in market.index else np.nan
            if np.isnan(gv) or not (gv > gate_thr):
                if prev is not None:
                    turns += 1
                    prev = None
                continue
        picks = tuple(selector(p.iloc[i - 1])) if i > 0 else ()
        if picks:
            vals = [p.iloc[i][f"{c}_ret"] for c in picks
                    if not np.isnan(p.iloc[i][f"{c}_ret"])]
            if vals:
                port[i] = float(np.mean(vals))
                held_days += 1
            if skip_days_after_crash and i + 1 < n:
                c = picks[0]
                row1 = p.iloc[i]
                trig = False
                if use_d2 and not np.isnan(row1[f"{c}_a5_d"]) and row1[f"{c}_a5_d"] < -20:
                    trig = True
                if trail and not np.isnan(row1[f"{c}_close"]):
                    buy_ref = p.iloc[i - 1][f"{c}_close"]
                    if not np.isnan(buy_ref) and row1[f"{c}_close"] <= buy_ref * (1 - trail):
                        trig = True
                if trig:
                    skip = 1
        if picks != prev:
            turns += 1
            prev = picks
    return port, turns, held_days


def sel_e1c_r2(p, codes, row, r2_min=0.4, k=1):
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


def sel_group_best(p, codes, row, mode="single", k=1, excl=()):
    """组间轮动：属性池 A10 均值最强 → 池内单强或等权（多标签票可属多池，全池公平）"""
    gs = {}
    for c in codes:
        a10 = row[f"{c}_a10"]
        if np.isnan(a10) or a10 <= 0:
            continue
        for g in ATTR_POOL:
            if g in excl or c not in ATTR_POOL[g]:
                continue
            gs.setdefault(g, []).append((c, a10))
    if not gs:
        return []
    best_g = max(gs, key=lambda g: np.mean([a for _, a in gs[g]]))
    members = sorted(gs[best_g], key=lambda x: x[1], reverse=True)
    if mode == "single":
        return [members[0][0]]
    return [c for c, _ in members[:k]]


def sel_full(r2_min=0.4, k=1):
    def f(p, codes, row):
        return sel_e1c_r2(p, codes, row, r2_min, k)
    return f


def main():
    p, dfs = build_panel()
    codes = sorted(set(c[:-4] for c in p.columns if c.endswith("_a10")))
    market = load_market()
    # label 列（组判定用）
    for c, d in dfs.items():
        p[f"{c}_label"] = d["label"].iloc[0] if len(d) else ""
    n = len(p)

    print("=" * 110)
    print(f"大盘择时 + 池子选择（510300 大盘信号；t日信号→t+1持有；基准 {len(codes)}只等权）")
    print("=" * 110)

    def show(name, port, t, held):
        r = float((1 + port).prod()) - 1
        dd = max_dd(port)
        print(f"{name:<38}{r*100:>+10.2f}%{r*100-33.22:>+9.2f}pt{dd*100:>+8.1f}%{t:>7}{t/3:>7.0f}次/年{held*100/(n-1):>7.0f}%")
    print(f"\n{'策略':<38}{'收益':>10}{'超额':>9}{'最大回撤':>8}{'换手':>7}{'年化':>7}{'持仓率':>7}")
    print("-" * 110)

    # ═══ 1. 大盘 A20 闸门扫描 × 全池轮动（E1c+R²0.4+D2+trail） ═══
    print("【1】大盘 A20 闸门 × 全池轮动（E1c+R²0.4+D2+trail6%）")
    for thr in (-10, -5, -3, 0, 3, 5):
        port, t, h = run_rot(p, codes, lambda row: sel_e1c_r2(p, codes, row), gate=True,
                             market=market, gate_col="a20", gate_thr=thr,
                             skip_days_after_crash=True)
        show(f"闸门 A20>{thr}°", port, t, h)
    port, t, h = run_rot(p, codes, lambda row: sel_e1c_r2(p, codes, row),
                         skip_days_after_crash=True)
    show("无闸门（基线）", port, t, h)

    # ═══ 2. A10 / A5 闸门对比 ═══
    print("\n【2】闸门信号速度对比（全池轮动底座）")
    for col in ("a10", "a5"):
        for thr in (0, -3):
            port, t, h = run_rot(p, codes, lambda row: sel_e1c_r2(p, codes, row), gate=True,
                                 market=market, gate_col=col, gate_thr=thr,
                                 skip_days_after_crash=True)
            show(f"闸门 {col}>{thr}°", port, t, h)

    # ═══ 3. 锁仓盘（T1 42只等权）+ 大盘闸门 ═══
    print("\n【3】锁仓盘 T1（每票 A10>0&A20>0 才持，42只等权）+ 大盘闸门")
    def sel_t1(row):
        return [c for c in codes if not np.isnan(row[f"{c}_a10"]) and row[f"{c}_a10"] > 0
                and row[f"{c}_a20"] > 0]
    port, t, h = run_rot(p, codes, sel_t1)
    show("T1 无闸门（基线）", port, t, h)
    for thr in (-5, 0, 3):
        port, t, h = run_rot(p, codes, sel_t1, gate=True, market=market,
                             gate_col="a20", gate_thr=thr)
        show(f"T1 + 闸门 A20>{thr}°", port, t, h)

    # ═══ 4. 组间轮动（全属性池公平参与，无剔除） ═══
    print("\n【4】组间轮动（属性池 A10 均值最强，全池公平无剔除）")
    port, t, h = run_rot(p, codes, lambda row: sel_group_best(p, codes, row, "single"))
    show("组间单强", port, t, h)
    port, t, h = run_rot(p, codes, lambda row: sel_group_best(p, codes, row, "all", 5))
    show("组间等权5只", port, t, h)
    port, t, h = run_rot(p, codes, lambda row: sel_group_best(p, codes, row, "single"),
                         gate=True, market=market, gate_col="a20", gate_thr=0,
                         skip_days_after_crash=True)
    show("组间单强+闸门A20>0+D2/trail", port, t, h)

    # ═══ 5. 状态×池子（牛成长/震荡防守+商品/熊空仓） ═══
    print("\n【5】状态×池子（510300 A20：>+5°牛 / <-5°熊 / 其余震荡）")
    def sel_state(row):
        ds = p.index[p.index.searchsorted(row.name)] if row.name in p.index else None
        # row.name 是日期字符串
        gv = market.loc[row.name, "a20"] if row.name in market.index else np.nan
        if np.isnan(gv):
            return []
        if gv > 5:  # 牛段 → 成长
            return sel_attr(codes, row, ["成长"])
        if gv < -5:  # 熊段 → 商品
            return sel_attr(codes, row, ["商品"], 1)
        # 震荡段 → 防御+商品
        return sel_attr(codes, row, ["防御", "商品"])
    port, t, h = run_rot(p, codes, sel_state)
    show("牛成长/熊商品/震防御+商品", port, t, h)

    # 恒持成长对照
    sel_growth = lambda row: sel_attr(codes, row, ["成长"])
    port, t, h = run_rot(p, codes, sel_growth)
    show("恒持成长 top3", port, t, h)
    port, t, h = run_rot(p, codes, sel_growth, gate=True, market=market,
                         gate_col="a20", gate_thr=0, skip_days_after_crash=True)
    show("成长top3+闸门A20>0+D2/trail", port, t, h)

    # ═══ 6. 补测：成长池闸门扫描 / 各属性池恒持 / 朴素大盘择时 ═══
    print("\n【6】成长池 top3 闸门扫描 + 各属性池恒持对照")
    for thr in (-5, 0, 3, 5):
        port, t, h = run_rot(p, codes, sel_growth, gate=True, market=market,
                             gate_col="a20", gate_thr=thr, skip_days_after_crash=True)
        show(f"成长top3+闸门A20>{thr}°+D2/trail", port, t, h)

    port, t, h = run_rot(p, codes, lambda row: sel_attr(codes, row, ["防御", "商品"]))
    show("恒持防御+商品 top3", port, t, h)
    port, t, h = run_rot(p, codes, lambda row: sel_attr(codes, row, ["商品"], 1))
    show("恒持商品 top1", port, t, h)
    port, t, h = run_rot(p, codes, lambda row: sel_attr(codes, row, ["慢牛"]))
    show("恒持慢牛 top3", port, t, h)

    # 朴素大盘择时：510300 本身 A10>0 且 A20>0 才持有
    p["510300_ret"] = market["close"].pct_change()
    def sel_mkt_only(row):
        if row.name not in market.index:
            return []
        m10, m20 = market.loc[row.name, "a10"], market.loc[row.name, "a20"]
        return ["510300"] if not np.isnan(m10) and m10 > 0 and m20 > 0 else []
    port, t, h = run_rot(p, codes, sel_mkt_only)
    show("仅持510300(A10>0&A20>0) 朴素择时", port, t, h)

    # ═══ 7. 状态×池 交叉表（回答"熊市哪组好"） ═══
    print("\n【7】状态×池 交叉表（实时 A20 分档：>5°牛 / <-5°熊 / 其余震荡；段内各池 topK 收益）")
    def state_of(ds):
        if ds not in market.index:
            return "?"
        a = market.loc[ds, "a20"]
        if np.isnan(a):
            return "?"
        return "牛" if a > 5 else ("熊" if a < -5 else "震荡")

    def seg_rets(selector):
        res = {s: {"days": 0, "rets": []} for s in ("牛", "熊", "震荡")}
        for i in range(1, len(p)):
            ds = p.index[i]
            s = state_of(ds)
            if s == "?":
                continue
            res[s]["days"] += 1
            picks = selector(p.iloc[i - 1])
            if not picks:
                continue
            vals = [p.iloc[i][f"{c}_ret"] for c in picks
                    if not np.isnan(p.iloc[i][f"{c}_ret"])]
            if vals:
                res[s]["rets"].append(float(np.mean(vals)))
        out = {}
        for s, v in res.items():
            r = float(np.prod(1 + np.array(v["rets"]))) - 1 if v["rets"] else 0.0
            out[s] = (v["days"], r)
        return out

    def sel_topk(row, k):
        cands = [c for c in codes
                 if not np.isnan(row[f"{c}_a10"]) and not np.isnan(row[f"{c}_a20"])
                 and row[f"{c}_a10"] > 0 and row[f"{c}_a20"] > 0]
        cands.sort(key=lambda c: row[f"{c}_a10"], reverse=True)
        return cands[:k]

    # 双属性修正（用户指出）：有色/煤炭/钢铁/油气/稀土 = 商品+周期 双重属性，
    # 周期组原 9 只里 5 只是商品票——拆开验证熊市强势到底来自哪个属性
    COMMOD_CYCL = ["512400", "515220", "515210", "159697", "516780"]  # 商品+周期（有色煤炭钢铁油气稀土）
    PURE_CYCL = ["512880", "512800", "512070", "512200"]              # 纯周期金融（证券银行非银地产）
    PURE_COMMOD = ["518880", "159985", "161226", "501018"]            # 纯商品（黄金豆粕白银原油）

    def sel_codes(row, codes_list, k=3):
        cand = [c for c in codes if c in codes_list and not np.isnan(row[f"{c}_a10"])
                and not np.isnan(row[f"{c}_a20"]) and row[f"{c}_a10"] > 0 and row[f"{c}_a20"] > 0]
        cand.sort(key=lambda c: row[f"{c}_a10"], reverse=True)
        return cand[:k]

    selectors = {
        "成长top3": lambda row: sel_attr(codes, row, ["成长"]),
        "事件top3": lambda row: sel_attr(codes, row, ["事件"]),
        "海外top3": lambda row: sel_attr(codes, row, ["海外"]),
        "慢牛top3": lambda row: sel_attr(codes, row, ["慢牛"]),
        "防御top3": lambda row: sel_attr(codes, row, ["防御"]),
        "周期top3": lambda row: sel_attr(codes, row, ["周期"]),
        "商品top1": lambda row: sel_attr(codes, row, ["商品"], 1),
        "金融top3": lambda row: sel_attr(codes, row, ["金融"]),
        # 双属性交集验证：熊市强势到底来自哪个属性
        "商品+周期top3": lambda row: sel_codes(row, COMMOD_CYCL),
        "纯周期金融top3": lambda row: sel_codes(row, PURE_CYCL),
        "纯商品top3": lambda row: sel_codes(row, PURE_COMMOD),
        "全池top3": lambda row: sel_topk(row, 3),
        "全池单强": lambda row: sel_topk(row, 1),
    }
    states = ("牛", "熊", "震荡")
    hdr = "池/打法".ljust(14) + "".join(f"{s:>14}" for s in states) + "    合计"
    print(hdr)
    print("-" * len(hdr) * 2)
    for name, sel in selectors.items():
        seg = seg_rets(sel)
        cells = []
        for s in states:
            d, r = seg[s]
            cells.append(f"{r*100:+7.2f}%({d}天)")
        # 合计收益：全部状态日累计
        tot = []
        for i in range(1, len(p)):
            picks = sel(p.iloc[i - 1])
            if not picks:
                continue
            vals = [p.iloc[i][f"{c}_ret"] for c in picks if not np.isnan(p.iloc[i][f"{c}_ret"])]
            if vals:
                tot.append(float(np.mean(vals)))
        tr = float(np.prod(1 + np.array(tot))) - 1 if tot else 0.0
        print(f"{name:<14}" + "".join(f"{c:>14}" for c in cells) + f"  {tr*100:+.1f}%")
    print(f"\n天数参考：牛={sum(1 for i in range(1,len(p)) if state_of(p.index[i])=="牛")}  "
          f"熊={sum(1 for i in range(1,len(p)) if state_of(p.index[i])=="熊")}  "
          f"震荡={sum(1 for i in range(1,len(p)) if state_of(p.index[i])=="震荡")}")

    # 周期组内各票被选中频次（按状态段）——看熊市强势票到底是谁
    from collections import Counter
    cnt = {s: Counter() for s in ("牛", "熊", "震荡")}
    sel_cyc = lambda row: sel_attr(codes, row, ["周期"])
    for i in range(1, len(p)):
        s = state_of(p.index[i])
        if s == "?":
            continue
        for c in sel_cyc(p.iloc[i - 1]):
            cnt[s][c] += 1
    print("\n  周期top3 选中频次（按状态段）：")
    for s in ("牛", "熊", "震荡"):
        parts = [f"{c}:{n}" for c, n in cnt[s].most_common()]
        print(f"    {s}: {', '.join(parts) if parts else '(无)'}")

    # ═══ 8. 改进状态切池：按交叉表每段最优池（牛成长 / 熊全池单强 / 震商品top1） ═══
    print("\n【8】改进状态切池（牛→成长top3 / 熊→全池单强 / 震→商品top1）")
    def sel_state2(row):
        ds = row.name
        if ds not in market.index:
            return []
        a20 = market.loc[ds, "a20"]
        if np.isnan(a20):
            return []
        if a20 > 5:
            return sel_growth(row)
        if a20 < -5:
            return sel_topk(row, 1)
        return sel_attr(codes, row, ["商品"], 1)
    port, t, h = run_rot(p, codes, sel_state2)
    show("改进状态切池(牛成长/熊单强/震商品)", port, t, h)

    # ═══ 9. 周期结构：状态段统计 / 切换边界惩罚 / 确认过滤 / 信号速度 ═══
    print("\n【9】周期结构（状态段 / 切换边界 / 确认过滤 / A10快速信号）")
    all_days = list(p.index)
    seq_full = [state_of(d) for d in all_days]

    # a. 状态段统计
    segments = []
    cur, start = seq_full[0], 0
    for i in range(1, len(seq_full)):
        if seq_full[i] != cur:
            segments.append((cur, start, i - 1))
            cur, start = seq_full[i], i
    segments.append((cur, start, len(seq_full) - 1))
    for st in ("牛", "熊", "震荡"):
        lens = [e - s + 1 for s_, s, e in segments if s_ == st]
        if lens:
            print(f"  {st}: {len(lens)}段  平均{np.mean(lens):.0f}天  最长{max(lens)}天  最短{min(lens)}天")
    print(f"  状态切换共 {len(segments)-1} 次")

    # b. 切换边界惩罚：状态变更后第1~3天 vs 平时（改进切池逐日收益）
    seq_ret = []
    for i in range(1, len(p)):
        picks = sel_state2(p.iloc[i - 1])
        vals = [p.iloc[i][f"{c}_ret"] for c in picks if not np.isnan(p.iloc[i][f"{c}_ret"])]
        seq_ret.append(float(np.mean(vals)) if vals else 0.0)
    switch_idx = [i for i in range(1, len(seq_full) - 1) if seq_full[i] != seq_full[i - 1]]
    print(f"\n  改进切池日收益均值 {np.mean(seq_ret)*100:+.3f}%")
    for k in (0, 1, 2):
        idxs = [i + k for i in switch_idx if i + k < len(seq_ret)]
        if idxs:
            m = float(np.mean([seq_ret[i] for i in idxs])) * 100
            print(f"  状态变更后第{k+1}天: {m:+.3f}% (n={len(idxs)})")

    # c. 确认过滤：连续 n 天同状态才切换（保持原状态直到确认）
    def conf_state(n):
        out, last = [], seq_full[0]
        for i in range(len(seq_full)):
            if i >= n - 1 and len(set(seq_full[i - n + 1:i + 1])) == 1:
                last = seq_full[i]
            out.append(last)
        return out

    def sel_stateN(row, cs):
        ds = row.name
        if ds not in cs.index:
            return []
        st = cs.loc[ds]
        if st == "牛":
            return sel_growth(row)
        if st == "熊":
            return sel_topk(row, 1)
        return sel_attr(codes, row, ["商品"], 1)

    for n in (2, 3, 5):
        cs = pd.Series(conf_state(n), index=all_days)
        port, t, h = run_rot(p, codes, lambda row, cs=cs: sel_stateN(row, cs))
        show(f"改进切池+确认{n}天", port, t, h)

    # d. A10 快速分档 vs A20（滞后惩罚量化）
    def sel_stateA10(row):
        ds = row.name
        if ds not in market.index:
            return []
        a10m = market.loc[ds, "a10"]
        if np.isnan(a10m):
            return []
        if a10m > 5:
            return sel_growth(row)
        if a10m < -5:
            return sel_topk(row, 1)
        return sel_attr(codes, row, ["商品"], 1)
    port, t, h = run_rot(p, codes, sel_stateA10)
    show("改进切池(A10分档) 快速信号", port, t, h)

    # e. 确认3天 × A10 快速信号叠加
    def state_of_a10(ds):
        if ds not in market.index:
            return "?"
        a = market.loc[ds, "a10"]
        if np.isnan(a):
            return "?"
        return "牛" if a > 5 else ("熊" if a < -5 else "震荡")

    seq_a10 = [state_of_a10(d) for d in all_days]
    cs3a = pd.Series(conf_state(3), index=all_days)
    def sel_stateA10C3(row, cs=cs3a):
        ds = row.name
        if ds not in cs.index:
            return []
        st = cs.loc[ds]
        if st == "牛":
            return sel_growth(row)
        if st == "熊":
            return sel_topk(row, 1)
        return sel_attr(codes, row, ["商品"], 1)
    port, t, h = run_rot(p, codes, sel_stateA10C3)
    show("改进切池(A10分档+确认3天)", port, t, h)

    # ═══ 10. 商品池剔除黄金归因（518880 黄金 / 161226 白银 金银联动） ═══
    print("\n【10】商品池剔除黄金/白银（收益来源归因：黄金一票撑起商品全天候？）")
    COMMOD_ALL = ATTR_POOL["商品"]                                    # 9只
    COMMOD_NO_GOLD = [c for c in COMMOD_ALL if c != "518880"]         # 8只（剔黄金）
    COMMOD_NO_METAL = [c for c in COMMOD_ALL if c not in ("518880", "161226")]  # 7只（剔金银）

    def sel_list(row, codes_list, k=1):
        cand = [c for c in codes if c in codes_list and not np.isnan(row[f"{c}_a10"])
                and not np.isnan(row[f"{c}_a20"]) and row[f"{c}_a10"] > 0 and row[f"{c}_a20"] > 0]
        cand.sort(key=lambda c: row[f"{c}_a10"], reverse=True)
        return cand[:k]

    variants = (
        ("商品top1 原9只", COMMOD_ALL, 1),
        ("商品top1 剔黄金", COMMOD_NO_GOLD, 1),
        ("商品top1 剔金银", COMMOD_NO_METAL, 1),
        ("纯商品top3 原4只", PURE_COMMOD, 3),
        ("纯商品top3 剔黄金", [c for c in PURE_COMMOD if c != "518880"], 3),
        ("纯商品top3 剔金银", [c for c in PURE_COMMOD if c not in ("518880", "161226")], 3),
    )
    print("池/打法".ljust(24) + "".join(f"{s:>14}" for s in ("牛", "熊", "震荡")) + "    合计")
    print("-" * 100)
    for name, cl, k in variants:
        seg = seg_rets(lambda row, cl=cl, k=k: sel_list(row, cl, k))
        cells = []
        for s in ("牛", "熊", "震荡"):
            d, r = seg[s]
            cells.append(f"{r*100:+7.2f}%({d}天)")
        tot = []
        for i in range(1, len(p)):
            picks = sel_list(p.iloc[i - 1], cl, k)
            if not picks:
                continue
            vals = [p.iloc[i][f"{c}_ret"] for c in picks if not np.isnan(p.iloc[i][f"{c}_ret"])]
            if vals:
                tot.append(float(np.mean(vals)))
        tr = float(np.prod(1 + np.array(tot))) - 1 if tot else 0.0
        print(f"{name:<24}" + "".join(f"{c:>14}" for c in cells) + f"  {tr*100:+.1f}%")

    # 商品top1 各状态段选中频次（黄金占比一眼看清）
    print("\n  商品top1 选中频次（按状态段，518880=黄金）：")
    for s in ("牛", "熊", "震荡"):
        cnt = Counter()
        for i in range(1, len(p)):
            if state_of(p.index[i]) != s:
                continue
            for c in sel_list(p.iloc[i - 1], COMMOD_ALL, 1):
                cnt[c] += 1
        parts = ", ".join(f"{c}:{n}" for c, n in cnt.most_common())
        print(f"    {s}: {parts if parts else '(无)'}")

    # 改进切池震段改用剔黄金商品（主推变体的稳健性）
    def sel_state2_nogold(row):
        ds = row.name
        if ds not in market.index:
            return []
        a20 = market.loc[ds, "a20"]
        if np.isnan(a20):
            return []
        if a20 > 5:
            return sel_growth(row)
        if a20 < -5:
            return sel_topk(row, 1)
        return sel_list(row, COMMOD_NO_GOLD, 1)
    port, t, h = run_rot(p, codes, sel_state2_nogold)
    show("改进切池(震段剔黄金商品)", port, t, h)
    port, t, h = run_rot(p, codes, sel_state2)
    show("改进切池(震段原商品)对照", port, t, h)

    # ═══ 11. 商品池构成定稿对照：官方池(159980有色期货已入池) vs 旧池(512400有色股票) ═══
    # 159980 已进 大池子/ + CODE_LABELS["商品"]，官方商品池 = ATTR_POOL["商品"]（9只）
    print("\n【11】商品池构成对照：官方池(159980有色期货) vs 旧池(512400有色股票)")
    COMMOD_NEW = ATTR_POOL["商品"]                                       # 官方9只
    COMMOD_OLD = [c for c in COMMOD_NEW if c != "159980"] + ["512400"]   # 对照：换回有色股票
    REAL_COMMOD = ["518880", "161226", "501018", "159985", "159980"]     # 全真商品价格 5只

    print("池/打法".ljust(28) + "".join(f"{s:>14}" for s in ("牛", "熊", "震荡")) + "    合计")
    print("-" * 108)
    for name, sel in (
        ("商品top1 官方新池(159980期货)", lambda r: sel_list(r, COMMOD_NEW, 1)),
        ("商品top1 旧池(512400股票)", lambda r: sel_list(r, COMMOD_OLD, 1)),
        ("真商品5只 金银油粕+期货 top1", lambda r: sel_list(r, REAL_COMMOD, 1)),
        ("真商品5只 top3", lambda r: sel_list(r, REAL_COMMOD, 3)),
    ):
        seg = seg_rets(sel)
        cells = []
        for s in ("牛", "熊", "震荡"):
            d, r = seg[s]
            cells.append(f"{r*100:+7.2f}%({d}天)")
        tot = []
        for i in range(1, len(p)):
            picks = sel(p.iloc[i - 1])
            if not picks:
                continue
            vals = [p.iloc[i][f"{c}_ret"] for c in picks if not np.isnan(p.iloc[i][f"{c}_ret"])]
            if vals:
                tot.append(float(np.mean(vals)))
        tr = float(np.prod(1 + np.array(tot))) - 1 if tot else 0.0
        print(f"{name:<28}" + "".join(f"{c:>14}" for c in cells) + f"  {tr*100:+.1f}%")

    # 改进切池震段商品池：官方新池（sel_state2 已自动用新池）vs 旧池
    def sel_state2_old(row):
        ds = row.name
        if ds not in market.index:
            return []
        a20 = market.loc[ds, "a20"]
        if np.isnan(a20):
            return []
        if a20 > 5:
            return sel_growth(row)
        if a20 < -5:
            return sel_topk(row, 1)
        return sel_list(row, COMMOD_OLD, 1)
    port, t, h = run_rot(p, codes, sel_state2)
    show("改进切池(震段官方商品池)", port, t, h)
    port, t, h = run_rot(p, codes, sel_state2_old)
    show("改进切池(震段旧商品池)对照", port, t, h)


if __name__ == "__main__":
    main()
