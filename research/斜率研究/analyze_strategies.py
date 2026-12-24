# -*- coding: utf-8 -*-
"""
基于斜率的打法体系批量回测 — 42 只 ETF × 20+ 种打法。

输出: 代码×打法 收益矩阵 + 性格组平均 + 每性格最优打法。
口径: 收盘价成交、次日生效、无费用、样本内探索（非绩效证明）。
"""

from pathlib import Path
import pandas as pd
import numpy as np

HERE = Path(__file__).resolve().parent
pd.set_option("display.width", 250)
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
        for n in (5, 10, 20, 30):
            df[f"a{n}_d"] = df[f"a{n}"].diff()
        df["bull_align"] = (df["a5"] > df["a10"]) & (df["a10"] > df["a20"]) & (df["a20"] > df["a30"])
        df["up3"] = (df["a5_d"] > 0) & (df["a5_d"].shift(1) > 0) & (df["a5_d"].shift(2) > 0)
        df["label"] = m["label"]
        dfs[m["code"]] = df.reset_index(drop=True)
    return dfs


def run_sim(df, make_pos):
    """通用模拟：make_pos(df) -> 每日目标仓位 Series（当日信号，次日生效）"""
    pos = make_pos(df).shift(1).fillna(0).clip(0, 2)  # 上限2：允许 T3 的 1.5 倍加仓真实生效
    ret = (1 + df["ret"].fillna(0) * pos).prod() - 1
    return ret, pos.mean()


# ═══════════ A. 趋势锁仓族 ═══════════
def s_t1(df):  # 1 基础锁仓
    return run_sim(df, lambda d: ((d["a10"] > 0) & (d["a20"] > 0)).astype(float))

def s_t2(df):  # 2 锁仓+过热减半
    def f(d):
        p = ((d["a10"] > 0) & (d["a20"] > 0)).astype(float)
        p[d["a5"] > 60] = 0.5
        return p
    return run_sim(df, f)

def s_t3(df):  # 3 锁仓+连续上升3天加仓(×1.5)
    def f(d):
        p = ((d["a10"] > 0) & (d["a20"] > 0)).astype(float)
        p[d["up3"]] = p[d["up3"]] * 1.5
        return p
    return run_sim(df, f)

def s_t4(df):  # 4 锁仓+移动止盈(A5自峰值回落>20°平仓)
    a5 = df["a5"].values
    peak = pd.Series(a5).cummax()
    stop = pd.Series(a5) < peak - 20
    def f(d):
        p = ((d["a10"] > 0) & (d["a20"] > 0)).astype(float)
        p[stop] = 0
        return p
    return run_sim(df, f)

def s_t5(df):  # 5 排列锁仓(更严)
    return run_sim(df, lambda d: d["bull_align"].astype(float))

def s_t6(df):  # 6 斜率通道(A5跌破20日最低离场)
    low20 = df["a5"].rolling(20).min().shift(1)  # 排除当日，前20日最低
    def f(d):
        p = ((d["a10"] > 0) & (d["a20"] > 0)).astype(float)
        p[d["a5"] < low20] = 0
        return p
    return run_sim(df, f)

def s_t7(df):  # 7 分级仓位(A5>40:满 / >20:半 / >0:1/4)
    def f(d):
        a5 = d["a5"]
        return pd.Series(np.where(a5 > 40, 1.0, np.where(a5 > 20, 0.5,
                         np.where(a5 > 0, 0.25, 0.0))), index=d.index)
    return run_sim(df, f)

# ═══════════ B. 回调买入族 ═══════════
def s_b1(df):  # 8 回踩企稳(咕咕嘎嘎简化: A20>0 & A10>0 & 近3日A5有<0 & 今日回升)
    recent_neg = (df["a5"] < 0) | (df["a5"].shift(1) < 0) | (df["a5"].shift(2) < 0)
    signal = (df["a20"] > 0) & (df["a10"] > 0) & recent_neg & (df["a5"] > df["a5"].shift(1))
    def f(d):
        p = pd.Series(0.0, index=d.index)
        holding = False
        for i in range(len(d)):
            if not holding and signal.iloc[i]:
                holding = True
            if holding and (d["a10"].iloc[i] <= 0 or d["a20"].iloc[i] <= 0):
                holding = False
            p.iloc[i] = 1.0 if holding else 0.0
        return p
    return run_sim(df, f)

def s_b2(df):  # 9 零轴回踩(A10>0 & A5上穿0°)
    cross0 = (df["a5"] > 0) & (df["a5"].shift(1) <= 0)
    def f(d):
        p = pd.Series(0.0, index=d.index)
        p[(cross0 & (d["a10"] > 0))] = 1.0
        p[(d["a10"] <= 0) | (d["a20"] <= 0)] = 0.0  # 趋势关则清
        return p
    return run_sim(df, f)

def s_b3(df):  # 10 金叉+趋势确认(A5上穿A10 & A20>0)
    gold = (df["a5"] > df["a10"]) & (df["a5"].shift(1) <= df["a10"].shift(1))
    def f(d):
        p = pd.Series(0.0, index=d.index)
        p[gold & (d["a20"] > 0)] = 1.0
        p[(d["a10"] <= 0) | (d["a20"] <= 0)] = 0.0
        return p
    return run_sim(df, f)

def s_b4(df):  # 11 斜率双底(A5两低点抬升: 今日>昨日 & 昨日<前日 & 前日<大前日 & A20>0)
    dip1 = (df["a5"] < df["a5"].shift(1)) & (df["a5"].shift(1) > df["a5"].shift(2))
    def f(d):
        p = pd.Series(0.0, index=d.index)
        p[dip1 & (d["a5"] > d["a5"].shift(1)) & (d["a20"] > 0)] = 1.0
        p[(d["a10"] <= 0) | (d["a20"] <= 0)] = 0.0
        return p
    return run_sim(df, f)

# ═══════════ C. 高抛低吸族 ═══════════
def s_h1(df):  # 12 超跌反弹(A5<-45°买 / A5>0°卖, 仅A20>0)
    buy = (df["a5"] < -45) & (df["a20"] > 0)
    sell = df["a5"] > 0
    def f(d):
        p = pd.Series(0.0, index=d.index)
        holding = False
        for i in range(len(d)):
            if holding:
                if sell.iloc[i]:
                    holding = False
            else:
                if buy.iloc[i]:
                    holding = True
            p.iloc[i] = 1.0 if holding else 0.0
        return p
    return run_sim(df, f)

def s_h2(df):  # 13 极端反转(A5<-60°买 / >60°卖)
    buy = df["a5"] < -60
    sell = df["a5"] > 60
    def f(d):
        p = pd.Series(0.0, index=d.index)
        holding = False
        for i in range(len(d)):
            if holding:
                if sell.iloc[i]:
                    holding = False
            else:
                if buy.iloc[i]:
                    holding = True
            p.iloc[i] = 1.0 if holding else 0.0
        return p
    return run_sim(df, f)

def s_h3(df):  # 14 斜率网格(A5<-20买 / >20卖)
    buy = df["a5"] < -20
    sell = df["a5"] > 20
    def f(d):
        p = pd.Series(0.0, index=d.index)
        holding = False
        for i in range(len(d)):
            if holding:
                if sell.iloc[i]:
                    holding = False
            else:
                if buy.iloc[i]:
                    holding = True
            p.iloc[i] = 1.0 if holding else 0.0
        return p
    return run_sim(df, f)

# ═══════════ D. 防守止损族 ═══════════
def s_d1(df):  # 16 锁仓+斜率止损(A5<-30无条件离场)
    def f(d):
        p = ((d["a10"] > 0) & (d["a20"] > 0)).astype(float)
        p[d["a5"] < -30] = 0
        return p
    return run_sim(df, f)

def s_d2(df):  # 17 锁仓+加速止损(A5单日<-20°离场)
    crash = df["a5_d"] < -20
    def f(d):
        p = ((d["a10"] > 0) & (d["a20"] > 0)).astype(float)
        p[crash] = 0
        return p
    return run_sim(df, f)

def s_d3(df):  # 18 顶背离减仓(价新高 & A5低于20日前)
    price_hi = df["close"] == df["close"].rolling(20).max()
    def f(d):
        p = ((d["a10"] > 0) & (d["a20"] > 0)).astype(float)
        p[price_hi & (d["a5"] < d["a5"].shift(20))] = 0.5
        return p
    return run_sim(df, f)

# ═══════════ F. 复合族 ═══════════
def s_f1(df):  # 21 锁仓+量能确认(斜率上且放量: 量>5日均量)
    vol_ok = df["volume"] > df["volume"].rolling(5).mean()
    def f(d):
        p = ((d["a10"] > 0) & (d["a20"] > 0) & vol_ok).astype(float)
        return p
    return run_sim(df, f)

STRATS = {
    "T1基础锁仓": s_t1, "T2锁仓+减半": s_t2, "T3锁仓+加仓": s_t3,
    "T4锁仓+移动止盈": s_t4, "T5排列锁仓": s_t5, "T6斜率通道": s_t6,
    "T7分级仓位": s_t7, "B2零轴回踩": s_b2, "B3金叉确认": s_b3,
    "H1超跌反弹": s_h1, "H3斜率网格": s_h3,
    "D1斜率止损": s_d1, "D2加速止损": s_d2, "D3顶背离减仓": s_d3,
    "F1锁仓+量能": s_f1,
    # B4 斜率双底已剔除：A5 两日平滑后严格 V 底条件过苛刻，11 只全年零信号
}


def main():
    dfs = load_all()
    codes = sorted(dfs.keys())
    rows = []
    for code in codes:
        df = dfs[code]
        bh = df["close"].iloc[-1] / df["close"].iloc[0] - 1
        row = {"code": code, "label": df["label"].iloc[0], "买入持有": bh}
        for name, fn in STRATS.items():
            ret, _ = fn(df)
            row[name] = ret
        rows.append(row)
    mat = pd.DataFrame(rows)

    print("=" * 130)
    print("全样本 打法×标的 收益矩阵（买入持有为基准）")
    print("=" * 130)
    print(mat.round(4).to_string(index=False))

    # 与买入持有对比：胜率与平均超额
    print(f"\n各打法 vs 买入持有（{len(mat)} 只平均，超额>0 计胜）:")
    cols = [c for c in mat.columns if c not in ("code", "label", "买入持有")]
    for c in cols:
        exc = mat[c] - mat["买入持有"]
        print(f"  {c:<12} 平均 {mat[c].mean()*100:+7.2f}%  超额 {exc.mean()*100:+7.2f}%  "
              f"胜 {int((exc > 0).sum())}/{len(mat)}")

    # 性格组平均
    def grp(lbl):
        for g, kws in GROUPS.items():
            if any(k in lbl for k in kws):
                return g
        return "?"
    mat["group"] = mat["label"].apply(grp)
    print("\n按性格组平均收益:")
    gmean = mat.groupby("group")[["买入持有"] + cols].mean().round(4)
    print(gmean.to_string())
    print("\n每性格组最优打法:")
    for g in GROUPS:
        sub = mat[mat["group"] == g]
        best = sub[cols].mean().idxmax()
        worst = sub[cols].mean().idxmin()
        print(f"  {g:<6} 最优 {best:<12} {sub[best].mean()*100:+.2f}%  "
              f"最差 {worst:<12} {sub[worst].mean()*100:+.2f}%  "
              f"买入持有 {sub['买入持有'].mean()*100:+.2f}%")


if __name__ == "__main__":
    main()
