# -*- coding: utf-8 -*-
"""
乖离率(BIAS)因子测试 + 斜率上穿下穿事件统计 — 42 只 ETF 三年样本。

乖离率: BIAS_n = (close - MA_n) / MA_n × 100%
上穿下穿: A5↕A10 金叉死叉 / A5↕0轴 / A10↕0轴 / A5↕A20
统计: 交叉次数、交叉当日斜率度数(正负/大小分档)、交叉后未来收益
口径: 收盘价、无费用、样本内探索。
"""

from pathlib import Path
import pandas as pd
import numpy as np
from scipy.stats import spearmanr

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 260)
pd.set_option("display.max_columns", 40)

GROUPS = {
    "成长波动": ["科技", "新能源", "高端制造", "海外"],
    "消费慢牛": ["策略", "消费", "医药"],
    "周期脉冲": ["周期", "金融"],
    "防守稳健": ["交运公用"],
    "商品避险": ["商品"],
}


def load_all():
    manifest = pd.read_csv(HERE / "大池子" / "manifest.csv", encoding="utf-8-sig")
    dfs = {}
    for _, m in manifest.iterrows():
        df = pd.read_csv(HERE / "大池子" / f"{m['code']}_三年斜率.csv", encoding="utf-8-sig")
        df["date"] = pd.to_datetime(df["date"].astype(str), format="%Y%m%d")
        df["ret"] = df["close"].pct_change()
        df["label"] = m["label"]
        for n in (5, 10, 20, 30):
            ma = df["close"].rolling(n).mean()
            df[f"bias{n}"] = (df["close"] - ma) / ma * 100
        for n in (3, 5, 10):
            df[f"fwd{n}"] = df["close"].shift(-n) / df["close"] - 1
        dfs[m["code"]] = df.reset_index(drop=True)
    return dfs


def group_of(lbl):
    for g, kws in GROUPS.items():
        if any(k in lbl for k in kws):
            return g
    return "?"


def add_cross(d):
    d["x_a5a10_gold"] = (d["a5"] > d["a10"]) & (d["a5"].shift(1) <= d["a10"].shift(1))
    d["x_a5a10_dead"] = (d["a5"] < d["a10"]) & (d["a5"].shift(1) >= d["a10"].shift(1))
    d["x_a5a20_gold"] = (d["a5"] > d["a20"]) & (d["a5"].shift(1) <= d["a20"].shift(1))
    d["x_a5a20_dead"] = (d["a5"] < d["a20"]) & (d["a5"].shift(1) >= d["a20"].shift(1))
    d["x_a5z_up"] = (d["a5"] > 0) & (d["a5"].shift(1) <= 0)
    d["x_a5z_dn"] = (d["a5"] < 0) & (d["a5"].shift(1) >= 0)
    d["x_a10z_up"] = (d["a10"] > 0) & (d["a10"].shift(1) <= 0)
    d["x_a10z_dn"] = (d["a10"] < 0) & (d["a10"].shift(1) >= 0)
    return d


CROSSES = {
    "A5上穿A10": "x_a5a10_gold", "A5下穿A10": "x_a5a10_dead",
    "A5上穿A20": "x_a5a20_gold", "A5下穿A20": "x_a5a20_dead",
    "A5上穿0轴": "x_a5z_up",      "A5下穿0轴": "x_a5z_dn",
    "A10上穿0轴": "x_a10z_up",    "A10下穿0轴": "x_a10z_dn",
}


def main():
    dfs = load_all()
    dfs = {c: add_cross(df) for c, df in dfs.items()}
    codes = sorted(dfs.keys())

    # ══════ 一、乖离率因子 IC ══════
    print("=" * 110)
    print("一、乖离率 BIAS_n 与未来收益的 Spearman IC（* = p<0.05）")
    print("=" * 110)
    grp_cols = {}
    for c in codes:
        grp_cols[c] = group_of(dfs[c]["label"].iloc[0])
    for n in (5, 10, 20, 30):
        line = f"BIAS{n}: "
        for h in (3, 5, 10):
            all_bias, all_fwd = [], []
            for c in codes:
                sub = dfs[c].dropna(subset=[f"bias{n}", f"fwd{h}"])
                all_bias += list(sub[f"bias{n}"])
                all_fwd += list(sub[f"fwd{h}"])
            r, p = spearmanr(all_bias, all_fwd)
            star = "*" if p < 0.05 else " "
            line += f"fwd{h} {r:+.3f}{star}  "
        print(line)
    print("\n按性格组（BIAS10 → fwd5 / fwd10）:")
    for g in GROUPS:
        line = f"  {g}: "
        for h in (5, 10):
            bb, ff = [], []
            for c in codes:
                if grp_cols[c] != g:
                    continue
                sub = dfs[c].dropna(subset=["bias10", f"fwd{h}"])
                bb += list(sub["bias10"])
                ff += list(sub[f"fwd{h}"])
            r, p = spearmanr(bb, ff)
            star = "*" if p < 0.05 else " "
            line += f"fwd{h} {r:+.3f}{star}  "
        print(line)

    # ══════ 二、乖离率分桶 ══════
    print("\n" + "=" * 110)
    print("二、BIAS10 三分位 → 未来收益（低=深度贴水 / 高=大幅升水）")
    print("=" * 110)
    for g in ["全部"] + list(GROUPS):
        rows = []
        for c in codes:
            if g != "全部" and grp_cols[c] != g:
                continue
            sub = dfs[c].dropna(subset=["bias10", "fwd5", "fwd10"])
            if len(sub) < 30:
                continue
            q = pd.qcut(sub["bias10"], 3, labels=["低", "中", "高"])
            rows.append(sub.assign(q=q))
        if not rows:
            continue
        all_d = pd.concat(rows)
        g5 = all_d.groupby("q")["fwd5"].mean()
        g10 = all_d.groupby("q")["fwd10"].mean()
        print(f"  {g:<6} 低档 fwd5 {g5['低']*100:+6.2f}% fwd10 {g10['低']*100:+6.2f}%  "
              f"中档 {g5['中']*100:+6.2f}% / {g10['中']*100:+6.2f}%  "
              f"高档 {g5['高']*100:+6.2f}% / {g10['高']*100:+6.2f}%")

    # ══════ 三、极端乖离事件 ══════
    print("\n" + "=" * 110)
    print("三、极端乖离事件（BIAS10 超卖<-5% / 超买>+5%）")
    print("=" * 110)
    for tag, cond in [("超卖 BIAS10<-5%", lambda d: d["bias10"] < -5),
                      ("超买 BIAS10>+5%", lambda d: d["bias10"] > 5)]:
        ev = []
        for c in codes:
            sub = dfs[c][cond(dfs[c])]
            ev.append(sub)
        all_ev = pd.concat(ev)
        print(f"  {tag:<16} {len(all_ev):>4} 次  fwd3 {all_ev['fwd3'].mean()*100:+6.2f}%  "
              f"fwd5 {all_ev['fwd5'].mean()*100:+6.2f}%  fwd10 {all_ev['fwd10'].mean()*100:+6.2f}%  "
              f"次日 {all_ev['ret'].shift(-1).mean()*100:+6.2f}%")

    # ══════ 四、上穿下穿统计 ══════
    print("\n" + "=" * 110)
    print("四、上穿下穿事件统计（次数 / 交叉日 A5 度数均值 / 未来收益）")
    print("=" * 110)
    rows = []
    for name, col in CROSSES.items():
        ev = pd.concat([dfs[c][dfs[c][col]] for c in codes])
        rows.append({"事件": name, "次数": len(ev),
                     "交叉日A5均值": ev["a5"].mean(),
                     "交叉日A5正占比": (ev["a5"] > 0).mean() * 100,
                     "fwd3": ev["fwd3"].mean(), "fwd5": ev["fwd5"].mean(),
                     "fwd10": ev["fwd10"].mean()})
    t = pd.DataFrame(rows).set_index("事件")
    for col in ["交叉日A5均值", "交叉日A5正占比", "fwd3", "fwd5", "fwd10"]:
        t[col] = t[col].round(3)
    print(t.to_string())

    # ══════ 五、交叉时度数大小分档 ══════
    print("\n" + "=" * 110)
    print("五、金叉/死叉按交叉日 A5 度数分档 → fwd10（度数大小是否有信息）")
    print("=" * 110)
    def bucket_table(name, col):
        ev = pd.concat([dfs[c][dfs[c][col]] for c in codes])
        ev = ev.dropna(subset=["a5", "fwd10"])
        b = pd.cut(ev["a5"], [-999, 0, 20, 45, 999], labels=["<0°", "0~20°", "20~45°", ">45°"])
        g = ev.groupby(b, observed=True).agg(次数=("fwd10", "size"),
                                              fwd10=("fwd10", "mean"))
        print(f"  {name}:")
        for idx, row in g.iterrows():
            print(f"    {str(idx):<6} 次数 {int(row['次数']):>4}  fwd10 {row['fwd10']*100:+6.2f}%")
    bucket_table("A5上穿A10(金叉)", "x_a5a10_gold")
    bucket_table("A5下穿A10(死叉)", "x_a5a10_dead")
    bucket_table("A5上穿0轴", "x_a5z_up")
    bucket_table("A5下穿0轴", "x_a5z_dn")

    # ══════ 六、交叉方向 × 度数正负 4 象限 ══════
    print("\n" + "=" * 110)
    print("六、四象限：交叉方向 × 度数正负 → fwd10（正象限 vs 负象限）")
    print("=" * 110)
    for name, col in [("A5↕A10金叉", "x_a5a10_gold"), ("A5↕A10死叉", "x_a5a10_dead")]:
        ev = pd.concat([dfs[c][dfs[c][col]] for c in codes]).dropna(subset=["a5", "fwd10"])
        pos = ev[ev["a5"] > 0]
        neg = ev[ev["a5"] <= 0]
        print(f"  {name:<12} 交叉日A5>0: {len(pos):>4}次 fwd10 {pos['fwd10'].mean()*100:+6.2f}%  |  "
              f"A5≤0: {len(neg):>4}次 fwd10 {neg['fwd10'].mean()*100:+6.2f}%")

    # ══════ 七、粘合度（A5/A10/A20/A30 四线聚合程度） ══════
    print("\n" + "=" * 110)
    print("七、粘合度 = max(A5,A10,A20,A30) - min(...)，度数差（四线纠缠=酝酿变盘）")
    print("=" * 110)
    for c in codes:
        d = dfs[c]
        d["spread"] = d[["a5", "a10", "a20", "a30"]].max(axis=1) - d[["a5", "a10", "a20", "a30"]].min(axis=1)
    # 粘合度 IC
    line = "粘合度 IC: "
    for h in (3, 5, 10):
        bb, ff = [], []
        for c in codes:
            sub = dfs[c].dropna(subset=["spread", f"fwd{h}"])
            bb += list(sub["spread"])
            ff += list(sub[f"fwd{h}"])
        r, p = spearmanr(bb, ff)
        star = "*" if p < 0.05 else " "
        line += f"fwd{h} {r:+.3f}{star}  "
    print("  " + line)
    # 分档
    print("  分档（度数差越小越粘合）→ fwd5 / fwd10:")
    for g in ["全部"] + list(GROUPS):
        rows = []
        for c in codes:
            if g != "全部" and grp_cols[c] != g:
                continue
            sub = dfs[c].dropna(subset=["spread", "fwd5", "fwd10"])
            rows.append(sub)
        if not rows:
            continue
        all_d = pd.concat(rows)
        b = pd.cut(all_d["spread"], [-1, 10, 20, 40, 999], labels=["<10°", "10~20", "20~40", ">40°"])
        gg = all_d.groupby(b, observed=True).agg(次=("fwd10", "size"), f5=("fwd5", "mean"), f10=("fwd10", "mean"))
        parts = [f"{idx} {int(r['次'])}次 f5 {r['f5']*100:+.1f}% f10 {r['f10']*100:+.1f}%"
                 for idx, r in gg.iterrows()]
        print(f"  {g:<6} " + " | ".join(parts))
    # 高粘合后突破方向
    print("  高粘合(<10°)之后 5 日内突破方向 → 突破后 fwd10:")
    for c in codes:
        d = dfs[c]
        for col in ["x_a5a10_gold", "x_a5a10_dead"]:
            d[f"{col}_fut5"] = (d[col].shift(-1).iloc[::-1].rolling(5, min_periods=1).max().iloc[::-1] > 0)
    for col, nm in [("x_a5a10_gold_fut5", "向上突破"), ("x_a5a10_dead_fut5", "向下突破")]:
        ev = pd.concat([dfs[c][(dfs[c]["spread"] < 10) & dfs[c][col]] for c in codes])
        print(f"    {nm}: {len(ev):>4}次  fwd10 {ev['fwd10'].mean()*100:+6.2f}%")
    ev0 = pd.concat([dfs[c][(dfs[c]["spread"] < 10) & ~dfs[c]["x_a5a10_gold_fut5"] & ~dfs[c]["x_a5a10_dead_fut5"]]
                     for c in codes])
    print(f"    (无突破): {len(ev0):>4}次  fwd10 {ev0['fwd10'].mean()*100:+6.2f}%")

    # ══════ 八、乖离率高抛低吸回测 ══════
    print("\n" + "=" * 110)
    print("八、乖离率(BIAS10)高抛低吸状态机：BIAS10<-X 买入 / >Y 卖出（±趋势过滤）")
    print("=" * 110)

    def sim_bias(df, buy_bias, sell_bias, need_trend):
        pos = 0.0
        mult = 1.0
        for i in range(len(df)):
            b = df["bias10"].iloc[i]
            if pos == 0.0:
                ok = b < -buy_bias
                if need_trend:
                    ok = ok and (df["a20"].iloc[i] > 0 or df["a10"].iloc[i] > 0)
                if i > 0 and ok and not np.isnan(df["close"].iloc[i]):
                    pos = df["close"].iloc[i]
            else:
                sell = b > sell_bias
                if need_trend:
                    sell = sell or (df["a20"].iloc[i] <= 0 and df["a10"].iloc[i] <= 0)
                if sell:
                    mult *= (1 + df["close"].iloc[i] / pos - 1)
                    pos = 0.0
        if pos != 0.0:
            mult *= df["close"].iloc[-1] / pos
        return mult - 1

    bh_avg = np.mean([dfs[c]["close"].iloc[-1] / dfs[c]["close"].iloc[0] - 1 for c in codes])
    print(f"{'买入X':>6} {'卖出Y':>6} {'过滤':>6} {'平均':>9}{'胜':>6}{'交易':>6}")
    best = (None, -1e9)
    for X in (5, 6, 8, 10):
        for Y in (0, 2):
            for tr in (False, True):
                rets = []
                ntr = 0
                for c in codes:
                    r = sim_bias(dfs[c], X, Y, tr)
                    rets.append(r)
                ma = np.mean(rets)
                if ma > best[1]:
                    best = (f"X={X},Y={Y},过滤={tr}", ma)
                print(f"{X:>6} {Y:>6} {str(tr):>6} {ma*100:+8.2f}% "
                      f"{int(np.sum(np.array(rets)>0)):>4}/42")
    print(f"\n基准：买入持有 {bh_avg*100:+.2f}%  ｜  最优 {best[0]} {best[1]*100:+.2f}%")


if __name__ == "__main__":
    main()
