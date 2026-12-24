# -*- coding: utf-8 -*-
"""
斜率因子研究（全样本版）— 12 只 ETF × 243 天，按性格分组验证规律普适性。

样本: research/斜率研究/*_三年斜率.csv（manifest.csv 记录性格标签）
验证:
  1. U 型分桶（极强/极弱好、平庸差）在不同性格组是否成立
  2. A20>0 中期开关在不同性格组的有效性
  3. 多头排列 / 连续爬坡信号
  4. 三种打法（趋势锁仓 / 高抛低吸 / 混合）每只 ETF 的收益对比
"""

import sys
from pathlib import Path
import pandas as pd
import numpy as np
from scipy.stats import spearmanr

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 40)

# 性格分组（关键词须与 manifest label 实际用词一致）
GROUPS = {
    "成长波动": ["科技", "新能源", "高端制造", "海外"],
    "消费慢牛": ["策略", "消费", "医药"],
    "周期脉冲": ["周期", "金融"],
    "防守稳健": ["交运公用"],
    "商品避险": ["商品"],
}
SLOPE_COLS = ["a5", "a10", "a20", "a30"]


def load_all():
    manifest = pd.read_csv(HERE / "大池子" / "manifest.csv", encoding="utf-8-sig")
    frames = []
    for _, m in manifest.iterrows():
        df = pd.read_csv(HERE / "大池子" / f"{m['code']}_三年斜率.csv", encoding="utf-8-sig")
        df["date"] = pd.to_datetime(df["date"].astype(str), format="%Y%m%d")
        df["code"] = m["code"]
        df["name"] = m["name"]
        df["label"] = m["label"]
        for g, kws in GROUPS.items():
            if any(k in m["label"] for k in kws):
                df["group"] = g
        frames.append(df)
    df = pd.concat(frames, ignore_index=True).sort_values(["code", "date"]).reset_index(drop=True)
    for n in (1, 3, 5, 10):
        df[f"fwd{n}"] = df.groupby("code")["close"].shift(-n) / df["close"] - 1
    df["ret"] = df.groupby("code")["close"].pct_change()
    for n in (5, 10, 20, 30):
        df[f"a{n}_d"] = df.groupby("code")[f"a{n}"].diff()
    df["bull_align"] = (df["a5"] > df["a10"]) & (df["a10"] > df["a20"]) & (df["a20"] > df["a30"])
    df["up_streak"] = df.groupby("code")["a5_d"].apply(
        lambda s: s.gt(0).astype(int).groupby((s.gt(0) != s.gt(0).shift()).cumsum()).cumsum()
    ).reset_index(drop=True)
    return df


def fmt(x, pct=True):
    if pd.isna(x):
        return "   —"
    return f"{x*100:+.2f}%" if pct else f"{x:+.1f}°"


def q3_bucket(df, col, key="fwd10"):
    """三分位分桶（按整体分位）→ 未来收益，返回三档"""
    out = {}
    q = df[col].quantile([1 / 3, 2 / 3])
    lo, hi = q.iloc[0], q.iloc[1]
    for tag, cond in [("低", df[col] <= lo), ("中", (df[col] > lo) & (df[col] <= hi)), ("高", df[col] > hi)]:
        sub = df[cond]
        out[tag] = (len(sub), sub[col].mean(), sub[key].mean())
    return out


def simulate(df):
    """三种打法模拟（收盘价、无费用、次日生效）"""
    bh = df["close"].iloc[-1] / df["close"].iloc[0] - 1
    pos = (df["a10"] > 0) & (df["a20"] > 0)
    trend = (1 + df["ret"].fillna(0) * pos.shift(1).fillna(False)).prod() - 1
    pos3 = pos.astype(float)
    pos3[df["a5"] > 60] = 0.5
    hybrid = (1 + df["ret"].fillna(0) * pos3.shift(1).fillna(0)).prod() - 1
    sell, buy = df["a5"] > 45, (df["a5"] < 0) & (df["a10"] > 0)
    holding, r2 = False, []
    for i in range(len(df)):
        if holding:
            r2.append(df["ret"].iloc[i])
            if sell.iloc[i]:
                holding = False
        else:
            r2.append(0.0)
            if buy.iloc[i]:
                holding = True
    hilo = (1 + pd.Series(r2)).prod() - 1
    return {"买入持有": bh, "趋势锁仓": trend, "高抛低吸": hilo, "混合(锁仓+60°减半)": hybrid,
            "锁仓仓位占比": pos.mean()}


def main():
    df = load_all()
    print(f"全样本: {len(df)} 行 / {df['code'].nunique()} 只 / "
          f"{df['date'].min().date()} ~ {df['date'].max().date()}\n")

    # ── 一、各只概况 ──
    print("=" * 100)
    print("一、样本概况（按性格分组）")
    print("=" * 100)
    print(f"{'code':<8}{'性格':<12}{'区间涨幅':>8}{'日均':>8}{'A5均值':>8}{'A5σ':>7}"
          f"{'A20正占':>8}{'A5>45°占':>8}{'A5<-45°占':>8}")
    for c, g in df.groupby("code"):
        print(f"{c:<8}{g['label'].iloc[0]:<12}"
              f"{(g['close'].iloc[-1]/g['close'].iloc[0]-1)*100:+7.1f}%"
              f"{g['ret'].mean()*100:+7.3f}%"
              f"{g['a5'].mean():+7.1f}°{g['a5'].std():6.1f}°"
              f"{(g['a20']>0).mean()*100:6.0f}%"
              f"{(g['a5']>45).mean()*100:6.0f}%"
              f"{(g['a5']<-45).mean()*100:6.0f}%")

    # ── 二、IC ──
    print("\n" + "=" * 100)
    print("二、斜率与未来收益 IC（全样本 + 按性格组）")
    print("=" * 100)
    print(f"{'组':<8}| {'因子':<5} | {'fwd1':>7} {'fwd3':>7} {'fwd5':>7} {'fwd10':>7}")
    for col in ("a5", "a10"):
        for gname, sub in [("全部", df)] + [(g, df[df["group"] == g]) for g in GROUPS]:
            row = []
            for n in (1, 3, 5, 10):
                s = sub[[col, f"fwd{n}"]].dropna()
                rho, p = spearmanr(s[col], s[f"fwd{n}"])
                row.append(f"{rho:+.3f}{'*' if p < 0.05 else ' '}")
            print(f"{gname:<8}| {col:<5} | " + " ".join(f"{x:>7}" for x in row))

    # ── 三、U 型分桶验证（A5 三分位 × 性格组） ──
    print("\n" + "=" * 100)
    print("三、U 型分桶验证 — A5 三分位(低/中/高) → fwd10 均值（每格: N/均值）")
    print("=" * 100)
    print(f"{'组':<10}{'低档':>22}{'中档(平庸)':>22}{'高档':>22}")
    for gname, sub in [("全部", df)] + [(g, df[df["group"] == g]) for g in GROUPS]:
        b = q3_bucket(sub, "a5", "fwd10")
        cells = []
        for tag in ("低", "中", "高"):
            n, mean, f10 = b[tag]
            cells.append(f"{n}条/{mean:+5.1f}°→{f10*100:+.2f}%")
        print(f"{gname:<10}{cells[0]:>22}{cells[1]:>22}{cells[2]:>22}")

    # ── 四、A20 开关 ──
    print("\n" + "=" * 100)
    print("四、A20>0 开关（开 vs 关 → fwd5/fwd10）")
    print("=" * 100)
    print(f"{'组':<10}{'开 fwd5':>10}{'开 fwd10':>10}{'关 fwd5':>10}{'关 fwd10':>10}{'开-关(fwd10)':>14}")
    for gname, sub in [("全部", df)] + [(g, df[df["group"] == g]) for g in GROUPS]:
        on = sub[sub["a20"] > 0]
        off = sub[sub["a20"] <= 0]
        print(f"{gname:<10}{fmt(on['fwd5'].mean()):>10}{fmt(on['fwd10'].mean()):>10}"
              f"{fmt(off['fwd5'].mean()):>10}{fmt(off['fwd10'].mean()):>10}"
              f"{(on['fwd10'].mean()-off['fwd10'].mean())*100:+12.2f}%")

    # ── 五、信号 ──
    print("\n" + "=" * 100)
    print("五、强信号（全样本）")
    print("=" * 100)
    for name, cond in [("多头排列 A5>A10>A20>A30", df["bull_align"]),
                       ("A5 连续上升≥5天", df["up_streak"] >= 5)]:
        sig = df[cond]
        print(f"{name}: {len(sig)} 次 | fwd3 {fmt(sig['fwd3'].mean())}  "
              f"fwd5 {fmt(sig['fwd5'].mean())}  fwd10 {fmt(sig['fwd10'].mean())}")

    # ── 六、打法模拟 ──
    print("\n" + "=" * 100)
    print("六、打法模拟（每只：收盘成交、无费用）")
    print("=" * 100)
    rows = []
    for c, g in df.groupby("code"):
        r = simulate(g.reset_index(drop=True))
        r["code"], r["label"] = c, g["label"].iloc[0]
        rows.append(r)
    sim = pd.DataFrame(rows)
    show = sim[["code", "label", "买入持有", "趋势锁仓", "高抛低吸", "混合(锁仓+60°减半)", "锁仓仓位占比"]]
    print(show.to_string(index=False))
    print("\n按性格组平均:")
    sim["group"] = sim["label"].apply(
        lambda lbl: next((g for g, kws in GROUPS.items() if any(k in lbl for k in kws)), "?"))
    print(sim.groupby("group")[["买入持有", "趋势锁仓", "高抛低吸", "混合(锁仓+60°减半)"]]
          .mean().round(4).to_string())


if __name__ == "__main__":
    main()
